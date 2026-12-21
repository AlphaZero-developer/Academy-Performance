"""Поиск старых версий анкет в журнале Academy Life 0.983."""

import weakref
from operator import itemgetter

from . import history_check, save_frames

_REFERENCE_LIMIT = 1024
_FIELD_LIMIT = 524288
_key = itemgetter(0)


class _Schema:
	"""Только точные строки. Ни пары журнала, ни их значения здесь не удерживаются."""

	__slots__ = ("keys", "presence")

	def __init__(self, pairs):
		self.keys = tuple(map(_key, pairs))
		self.presence = None


class HistoryFields:
	"""Переиспользует проверенные схемы в пределах одного журнала Ren'Py."""

	def __init__(self, inspect):
		self.inspect = inspect
		self.schemas = {}
		self.previous = {}
		self.remaining = _FIELD_LIMIT
		self.log_id = None

	def begin(self, log):
		"""Сбрасывает подсказки при смене журнала. Каждую схему проверяет DLL."""
		self.previous = self.schemas if self.log_id == id(log) else {}
		self.schemas = {}
		self.remaining = _FIELD_LIMIT
		self.log_id = id(log)

	def read(self, state, pairs):
		"""Возвращает снимок без id_npc либо None для штатного разбора."""
		size = len(pairs)
		# Адрес списка служит только индексом. Даже при повторном использовании
		# адреса DLL сверяет каждую пару с неизменяемым кортежем ключей.
		identity = id(state)
		schema = self.schemas.get(identity) or self.previous.get(identity)
		if schema is None and size > self.remaining:
			return pairs if self.inspect(pairs, "id_npc", ()) else None
		status = self.inspect(pairs, "id_npc", schema.keys if schema else ())
		if status == 0:
			return None
		if status == 1:
			schema = _Schema(pairs)
		if identity not in self.schemas and size <= self.remaining:
			self.schemas[identity] = schema
			self.remaining -= size
		return DeferredFields(pairs, schema)


class DeferredFields:
	"""Снимок пар до момента, когда понадобится заполнить отсутствующие поля."""

	__slots__ = ("pairs", "schema")

	def __init__(self, pairs, schema):
		self.pairs = pairs
		self.schema = schema

	def presence(self):
		"""Штатная проверка внешности читает только наличие ключей."""
		if self.schema.presence is None:
			self.schema.presence = dict.fromkeys(self.schema.keys)
		return self.schema.presence


def is_record(value):
	return isinstance(value, dict) and "id_npc" in value and "gender_npc" in value


def _entries(log):
	yield from log.log
	if log.current is not None and all(entry is not log.current for entry in log.log):
		yield log.current


def _read_fields(state, saves, inspect):
	# Объекты после complete могут измениться. Кортеж удерживает те же пары
	# в том же порядке, но не копирует хеш-таблицу для каждого состояния.
	if inspect is not None and type(state) is list:
		if not state:
			return ()
		if len(state) >= 24:
			pairs = tuple(state)
			result = inspect.read(state, pairs)
			if result is not None:
				return result
	return saves._snapshot_state(state)


def _read_history(snapshot, saves, candidates, needs_restore, inspect=None):
	api = snapshot.renpy
	log = api.game.log
	if inspect is not None:
		inspect.begin(log)
	states = []
	for entry in _entries(log):
		for changes in entry.stores.values():
			candidates.extend(filter(is_record, changes.values()))

		for index, (obj, state) in enumerate(entry.objects):
			if index % 256 == 0:
				save_frames.checkpoint()
			if not isinstance(obj, dict):
				continue
			fields = _read_fields(state, saves, inspect)
			states.append((entry, index, obj, state, fields))
			if is_record(fields):
				candidates.append(fields)
				if needs_restore(fields):
					snapshot.sparse_root_states.add(id(state))

	for mutation in log.mutated.values():
		if mutation is not None:
			state = mutation[1]
			if type(state) is list and not state:
				continue
			fields = _read_fields(state, saves, inspect)
			if is_record(fields) and needs_restore(fields):
				snapshot.sparse_root_states.add(id(state))
	return states


def _old_appearances(candidates, states, needs_restore, pages, mapping, keys):
	# У общей внешности важен последний владелец, в том числе после обхода графа.
	owners = {id(value.get("appearance")): value for value in candidates}
	result = set()
	for position, row in enumerate(states):
		entry, index, obj, state, fields = row
		identity = id(obj)
		if fields is None or identity not in owners or identity in result:
			continue
		owner = owners[identity]
		if type(fields) is DeferredFields:
			fields = fields.presence()
		if type(fields) is tuple:
			# Пустая внешность всегда требует восстановления. Для страницы
			# оставляем чтение владельца, поскольку оно обновляет LRU.
			if (
				not fields and needs_restore is history_check.needs_restore
				and type(owner) is mapping and pages._page(owner) is None
				and keys(owner)
			):
				result.add(identity)
				continue
			fields = dict(fields)
			# Проверка и заполнение работают с одним снимком пар. Повторно
			# разбирать крупные состояния при применении не требуется.
			states[position] = entry, index, obj, state, fields
		previous = history_check.previous(owner, fields, needs_restore, pages, mapping, keys)
		if needs_restore(previous):
			result.add(identity)
	return result


def _refresh_graph(api, saves, direct):
	audit = [False]
	roots = saves._store_roots(api)
	found = list(saves._snapshot_graph(api, roots.values(), audit))
	found.extend(saves._snapshot_graph(api, (api.game.log,)))

	references = []
	for value in found:
		identity = id(value)
		if identity in direct:
			continue
		direct.add(identity)
		if len(references) >= _REFERENCE_LIMIT:
			audit[0] = True
			continue
		try:
			references.append(weakref.ref(value))
		except TypeError:
			audit[0] = True

	saves._legacy_graph_records = references
	saves._legacy_graph_dirty = False
	saves._legacy_graph_unsafe = audit[0]
	return found


def collect(snapshot, saves, needs_restore, inspect=None, keys=history_check.string_keys):
	"""Возвращает кандидатов, старую внешность и состояния в штатном порядке."""
	api = snapshot.renpy
	api.game.log.complete(False)
	saves._prune_derived_history(api)
	save_frames.checkpoint()
	candidates = [value for _, value in api.store._npc_store_items()]
	states = _read_history(snapshot, saves, candidates, needs_restore, inspect)
	save_frames.checkpoint()
	direct = set(map(id, candidates))
	for reference in saves._legacy_graph_records:
		value = reference()
		if value is not None:
			candidates.append(value)

	refresh = saves._legacy_graph_dirty or saves._legacy_graph_unsafe
	if refresh:
		candidates.extend(_refresh_graph(api, saves, direct))

	old = _old_appearances(
		candidates, states, needs_restore, snapshot.pages, api.revertable.RevertableDict, keys
	)
	if not refresh and not old and not any(map(needs_restore, candidates)):
		return None
	return candidates, old, states
