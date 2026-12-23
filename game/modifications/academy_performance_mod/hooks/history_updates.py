"""Временные замены записей rollback на время сериализации."""

from . import save_frames
from .history_candidates import (
	DeferredFields, RecordFields, _read_fields, empty_state, is_record, state_sequence,
)
from .history_check import string_keys


def _complete(snapshot, fields, default, keys):
	if type(fields) is RecordFields:
		fields = fields.full()
	if is_record(fields):
		source = snapshot.source(fields)
		root = True
	else:
		_, source, root = default
	if not isinstance(source, dict):
		return None

	# Пустой временный словарь не связан с живой анкетой. Для строковых
	# полей сразу строим отдельный список пар в порядке источника.
	if (
		not root and type(fields) is dict and not fields
		and type(source) is dict and keys(source)
	):
		return list(source.items())

	snapshot.fill(fields, source, root=root, remember=False)
	return list(fields.items())


def _pending_states(snapshot, states, check, keys):
	for row in states:
		entry, index, obj, state, fields = row
		if index % 256 == 0:
			save_frames.checkpoint()
		if fields is None:
			continue
		if type(fields) is RecordFields and fields.expanded is not None:
			fields = fields.expanded
		default = snapshot.defaults.get(id(fields)) or snapshot.defaults.get(id(obj))
		if default is None:
			yield row
			continue
		deferred = type(fields) is DeferredFields
		if deferred or type(fields) is tuple:
			# В кортеже гарантированно нет id_npc. Без владельца внешности
			# штатная проверка не читает ни одного поля.
			if snapshot.appearance_genders.get(id(obj)) is None:
				continue
			if not deferred:
				fields = dict(fields)
		if check(obj, state, fields.presence() if deferred else fields):
			if deferred:
				fields = dict(fields.pairs)
			replacement = _complete(snapshot, fields, default, keys)
			if replacement is not None:
				snapshot.states.append((entry, index, entry.objects[index]))
				entry.objects[index] = obj, replacement


def _pending_mutations(snapshot, saves, mutations, check, keys, reader):
	sequence = state_sequence(snapshot.renpy)
	for row in mutations:
		identity, mutation = row
		if mutation is None:
			continue
		reference, state = mutation
		if identity not in snapshot.defaults and empty_state(state, sequence):
			yield row
			continue
		default = snapshot.defaults.get(identity)
		if default is None and reader is not None:
			fields = _read_fields(state, saves, reader)
		else:
			fields = saves._snapshot_state(state)
		if default is None and not is_record(fields):
			yield row
		elif fields is not None and check(reference(), state, fields):
			replacement = _complete(snapshot, fields, default, keys)
			if replacement is not None:
				snapshot.mutations.append((identity, mutation))
				snapshot.renpy.game.log.mutated[identity] = reference, replacement


def apply(snapshot, saves, states, needs_restore=None, keys=string_keys, reader=None):
	"""Повторно проверяет отложенные записи после появления новых источников."""
	check = snapshot.state_needs_fill
	if needs_restore is not None:
		def check(obj, state, fields):
			if is_record(fields):
				return id(state) in snapshot.sparse_root_states
			gender = snapshot.appearance_genders.get(id(obj))
			return gender is not None and needs_restore({
				"gender_npc": gender,
				"appearance": fields,
			})

	mutations = list(snapshot.renpy.game.log.mutated.items())
	while states or mutations:
		# Восстановление корня может зарегистрировать вложенную внешность.
		# Порядок обхода сохраняется, удалений из середины списка нет.
		before = len(states) + len(mutations)
		sources = len(snapshot.defaults)
		states = list(_pending_states(snapshot, states, check, keys))
		mutations = list(_pending_mutations(snapshot, saves, mutations, check, keys, reader))
		# В штатном fill ключи defaults только добавляются. Ожидающие
		# строки без источника не станут доступными на следующем проходе.
		if needs_restore is not None and len(snapshot.defaults) == sources:
			break
		if len(states) + len(mutations) == before:
			break
