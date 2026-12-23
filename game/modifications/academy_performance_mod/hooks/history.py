"""Временные источники полей для старых состояний внешности в сохранении 0.983."""

import copy
import functools

from .. import diagnostics
from . import history_candidates, history_check, history_updates, replace, save_frames
from .history_fields import defaults as _appearance_defaults


class _CompleteRecord(dict):
	"""Полная анкета, поля которой уже применены к текущему снимку."""


def _already_filled(snapshot, value, appearance):
	parent = snapshot.defaults.get(id(value))
	child = snapshot.defaults.get(id(appearance))
	return (
		parent is not None
		and parent[0] is value
		and type(parent[1]) is _CompleteRecord
		and child is not None
		and child[0] is appearance
		and child[1] is parent[1]["appearance"]
		and snapshot.appearance_genders.get(id(appearance)) == value.get("gender_npc")
	)


def _remember_complete(snapshot, value, source, root):
	# Поля полной анкеты уже присутствуют. Сохраняем ту же точку возврата,
	# что и fill, без построения временных пар для каждого поля источника.
	identity = id(value)
	snapshot.defaults[identity] = value, source, root
	if identity not in snapshot.restored:
		# В отличие от tuple(items) словарь не удерживает отдельную пару
		# на каждое поле до конца dump. restore принимает оба представления.
		original = dict(dict.items(value))
		snapshot.restored[identity] = value, original, None


def _complete_pair(snapshot, value, source, records, mapping, keys):
	child = dict.get(value, "appearance")
	fields = source.get("appearance")
	if (
		type(child) is not mapping
		or type(fields) is not dict
		or value is child
		or records._page(child) is not None
		or not keys(value)
		or not keys(child)
		or not dict.keys(source) <= dict.keys(value)
		or not dict.keys(fields) <= dict.keys(child)
	):
		return False

	_remember_complete(snapshot, value, source, True)
	snapshot.appearance_genders[id(child)] = value.get("gender_npc")
	_remember_complete(snapshot, child, fields, False)
	dict.pop(value, "i", None)
	return True


def _expand_pages(original, records, mapping, keys=history_check.string_keys):
	@functools.wraps(original)
	def fill(snapshot, value, source, root=False, remember=True, seen=None):
		# У пустого состояния внешности нет своих полей. Для строковых
		# ключей update сохраняет порядок и ссылки без вызова чужого __hash__.
		if (
			not remember
			and not root
			and seen is None
			and type(value) is dict
			and not value
			and type(source) is dict
			and keys(source)
		):
			value.update(source)
			return

		identity = id(value)
		if (
			remember
			and type(value) is mapping
			and isinstance(source, dict)
			and identity not in snapshot.restored
			and (seen is None or identity not in seen)
		):
			page = records._page(value)
			if page is not None:
				# Предварительно собираем полную запись. Штатный restore вернёт
				# исходные пары и ту же страницу даже при ошибке сериализации.
				items = tuple(records.snapshot_items(value))
				snapshot.restored[identity] = value, tuple(dict.items(value)), page
				records._pages.pop(identity)
				dict.clear(value)
				dict.update(value, items)

		if (
			root
			and remember
			and seen is None
			and type(source) is _CompleteRecord
			and type(value) is mapping
			and _complete_pair(snapshot, value, source, records, mapping, keys)
		):
			return

		return original(snapshot, value, source, root, remember, seen)

	return fill


def _indexed_restore(original):
	@functools.wraps(original)
	def restore(snapshot):
		states = snapshot.states
		mutations = snapshot.mutations
		if not states or any(type(row[0].objects) is not list for row in states):
			return original(snapshot)

		if mutations:
			mutated = snapshot.renpy.game.log.mutated
			if type(mutated) is not dict:
				return original(snapshot)
			for identity, mutation in reversed(mutations):
				mutated[identity] = mutation

		# purge_unreachable удаляет часть списка. Старые позиции уже ненадёжны,
		# поэтому запоминаем первое совпадение по идентичности, как в игре.
		positions = {}
		for entry, _, previous in reversed(states):
			rows = entry.objects
			index = positions.get(id(rows))
			if index is None:
				index = {}
				for position, row in enumerate(rows):
					index.setdefault(id(row[0]), position)
				positions[id(rows)] = index
			position = index.get(id(previous[0]))
			if position is not None:
				rows[position] = previous

		snapshot.mutations = []
		snapshot.states = []
		try:
			return original(snapshot)
		finally:
			snapshot.mutations = mutations
			snapshot.states = states

	return restore


def install(api, cleanup, saves, records, inspect=None, native_keys=None):
	"""Ограничивает копирование в одном месте подготовки переносимого снимка."""
	snapshot = saves._PortableNpcSnapshot
	if saves.copy is not copy or records is None:
		return
	if any(
		getattr(method, "__globals__", None) is not vars(saves)
		for method in (
			snapshot.prepare,
			snapshot.fill,
			snapshot.state_needs_fill,
			snapshot.restore,
		)
	):
		return

	mapping = api.revertable.RevertableDict
	sequence = getattr(api.revertable, "RevertableList", None)
	reader = history_candidates.HistoryFields(inspect) if inspect is not None else None

	def keys(value):
		if native_keys is None:
			return history_check.string_keys(value)
		return native_keys(value, str) == 1

	def source(instance, value):
		appearance = value.get("appearance")
		if (
			type(value) is not mapping
			or type(appearance) is not mapping
			or appearance is value
			or "id_npc" in appearance
			or "gender_npc" in appearance
			or value.get("i")
		):
			return copy.deepcopy(value)

		# Владелец встречается в store, истории и графе. Повторный fill
		# нужен только при смене источника у него или у его внешности.
		if _already_filled(instance, value, appearance):
			return None

		result = _CompleteRecord(records.snapshot_items(value))
		result["appearance"] = _appearance_defaults(
			records.snapshot_items(appearance), mapping, records, sequence
		)
		return result

	defaults = diagnostics.measure_ui(api.write_log, "history defaults", source)
	collect = diagnostics.measure_ui(
		api.write_log, "history candidates", history_candidates.collect
	)
	update = diagnostics.measure_ui(api.write_log, "history updates", history_updates.apply)

	def prepare(instance):
		original = instance.renpy.store._npc_needs_restore
		needs_restore = history_check.select(original, mapping, records)
		check = needs_restore if needs_restore is history_check.needs_restore else None
		active = reader if check is not None else None
		batch = collect(instance, saves, needs_restore, active, keys)
		if batch is None:
			return

		candidates, old, states = batch
		for index, value in enumerate(candidates):
			if index % 32 == 0:
				save_frames.checkpoint()
			restore = needs_restore(value)
			if not restore and id(value.get("appearance")) not in old:
				continue
			if type(value) is history_candidates.RecordFields:
				value = value.full()
			if restore:
				fields = instance.source(value)
			else:
				fields = defaults(instance, value)
			if isinstance(fields, dict) and not needs_restore(fields):
				instance.fill(value, fields, root=True)

		save_frames.checkpoint()
		update(instance, saves, states, check, keys, active)
		save_frames.checkpoint()

	replace(cleanup, snapshot, "prepare", prepare)
	replace(cleanup, snapshot, "fill", _expand_pages(snapshot.fill, records, mapping, keys))
	indexed = _indexed_restore(snapshot.restore)

	def finish(instance):
		result = indexed(instance)
		save_frames.checkpoint()
		return result

	restore = diagnostics.measure_ui(api.write_log, "history restore", finish)
	replace(cleanup, snapshot, "restore", restore)
