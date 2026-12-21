"""Временные замены записей rollback на время сериализации."""

from .history_candidates import is_record


def _complete(snapshot, fields, default):
	if is_record(fields):
		source = snapshot.source(fields)
		root = True
	else:
		_, source, root = default
	if not isinstance(source, dict):
		return None

	snapshot.fill(fields, source, root=root, remember=False)
	return list(fields.items())


def _pending_states(snapshot, states):
	for row in states:
		entry, index, obj, state, fields = row
		if fields is None:
			continue
		default = snapshot.defaults.get(id(fields)) or snapshot.defaults.get(id(obj))
		if default is None:
			yield row
		elif snapshot.state_needs_fill(obj, state, fields):
			replacement = _complete(snapshot, fields, default)
			if replacement is not None:
				snapshot.states.append((entry, index, entry.objects[index]))
				entry.objects[index] = obj, replacement


def _pending_mutations(snapshot, saves, mutations):
	for identity, mutation in mutations:
		if mutation is None:
			continue
		reference, state = mutation
		fields = saves._snapshot_state(state)
		default = snapshot.defaults.get(identity)
		if default is None and not is_record(fields):
			yield identity, mutation
		elif fields is not None and snapshot.state_needs_fill(reference(), state, fields):
			replacement = _complete(snapshot, fields, default)
			if replacement is not None:
				snapshot.mutations.append((identity, mutation))
				snapshot.renpy.game.log.mutated[identity] = reference, replacement


def apply(snapshot, saves, states):
	"""Повторно проверяет отложенные записи после появления новых источников."""
	mutations = list(snapshot.renpy.game.log.mutated.items())
	while states or mutations:
		# Восстановление корня может зарегистрировать вложенную внешность.
		# Порядок обхода сохраняется, удалений из середины списка нет.
		before = len(states) + len(mutations)
		states = list(_pending_states(snapshot, states))
		mutations = list(_pending_mutations(snapshot, saves, mutations))
		if len(states) + len(mutations) == before:
			break
