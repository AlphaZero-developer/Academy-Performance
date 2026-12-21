"""Причины пропуска rollback при создании искусственной популяции стенда."""

from collections import Counter


def _status(change):
	if change is None:
		return "new"
	return "expired" if change[0]() is None else "tracked"


def observe_population(api, populate):
	"""Возвращает причины регистрации корней. В тесте вызывается вместо populate(api)."""
	import academy_npc_records as records

	before = {}
	mutations = api.game.log.mutated
	set_item = records._originals["__setitem__"]

	def observe(obj, key, value):
		# deepcopy создаёт пустой словарь через __new__, до первого mutator.
		if not dict.__len__(obj):
			identity = id(obj)
			before[identity] = _status(mutations[identity]) if identity in mutations else "free"
		return set_item(obj, key, value)

	records._originals["__setitem__"] = observe
	try:
		populate(api)
	finally:
		records._originals["__setitem__"] = set_item

	owners = {}
	counts = Counter()
	for _, record in api.store.academy_distribution_runtime.actors():
		identity = id(record)
		origin = before.get(identity, "unobserved")
		owners[identity] = origin
		current = _status(mutations[identity]) if identity in mutations else "absent"
		counts[origin, current] += 1
	return owners, counts


def stored_roots(log, owners):
	"""Считает корни непосредственно перед dump, не выводя данные персонажей."""
	entries = list(log.log)
	if log.current is not None and all(entry is not log.current for entry in entries):
		entries.append(log.current)
	return Counter(
		owners[id(obj)] for entry in entries for obj, _ in entry.objects if id(obj) in owners
	)
