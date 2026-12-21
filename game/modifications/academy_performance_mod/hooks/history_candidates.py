"""Поиск старых версий анкет в журнале Academy Life 0.983."""

import weakref

from . import history_check

_REFERENCE_LIMIT = 1024


def is_record(value):
	return isinstance(value, dict) and "id_npc" in value and "gender_npc" in value


def _entries(log):
	yield from log.log
	if log.current is not None and all(entry is not log.current for entry in log.log):
		yield log.current


def _read_history(snapshot, saves, candidates, needs_restore):
	api = snapshot.renpy
	log = api.game.log
	states = []
	for entry in _entries(log):
		for changes in entry.stores.values():
			candidates.extend(filter(is_record, changes.values()))

		for index, (obj, state) in enumerate(entry.objects):
			if not isinstance(obj, dict):
				continue
			fields = saves._snapshot_state(state)
			states.append((entry, index, obj, state, fields))
			if is_record(fields):
				candidates.append(fields)
				if needs_restore(fields):
					snapshot.sparse_root_states.add(id(state))

	for mutation in log.mutated.values():
		if mutation is not None:
			fields = saves._snapshot_state(mutation[1])
			if is_record(fields) and needs_restore(fields):
				snapshot.sparse_root_states.add(id(mutation[1]))
	return states


def _old_appearances(candidates, states, needs_restore, pages, mapping):
	# У общей внешности важен последний владелец, в том числе после обхода графа.
	owners = {id(value.get("appearance")): value for value in candidates}
	result = set()
	for _, _, obj, _, fields in states:
		identity = id(obj)
		if fields is None or identity not in owners or identity in result:
			continue
		owner = owners[identity]
		previous = history_check.previous(owner, fields, needs_restore, pages, mapping)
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


def collect(snapshot, saves, needs_restore):
	"""Возвращает кандидатов, старую внешность и состояния в штатном порядке."""
	api = snapshot.renpy
	api.game.log.complete(False)
	saves._prune_derived_history(api)
	candidates = [value for _, value in api.store._npc_store_items()]
	states = _read_history(snapshot, saves, candidates, needs_restore)
	direct = set(map(id, candidates))
	for reference in saves._legacy_graph_records:
		value = reference()
		if value is not None:
			candidates.append(value)

	refresh = saves._legacy_graph_dirty or saves._legacy_graph_unsafe
	if refresh:
		candidates.extend(_refresh_graph(api, saves, direct))

	old = _old_appearances(
		candidates, states, needs_restore, snapshot.pages, api.revertable.RevertableDict
	)
	if not refresh and not old and not any(map(needs_restore, candidates)):
		return None
	return candidates, old, states
