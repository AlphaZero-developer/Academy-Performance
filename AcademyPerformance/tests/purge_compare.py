"""Парное измерение purge_unreachable. Только для изолированной копии игры."""

from time import perf_counter


def _signature(entries):
	# Движок заново создаёт пары, сохраняя исходные объект и состояние.
	return [
		(entry.purged, [(id(obj), id(state)) for obj, state in entry.objects])
		for entry in entries
	]


def compare(log, reference, candidate):
	"""Сравнивает состав и время очистки. В конце восстанавливает входной журнал."""
	entries = tuple(log.log)
	if any(type(entry.objects) is not list for entry in entries):
		raise TypeError("Нужны штатные списки Rollback.objects")
	# Ren'Py меняет objects на месте через del и extend. Сохранить только
	# ссылку недостаточно, уже второй вызов начнёт с сокращённого списка.
	saved = [(entry, entry.objects, entry.objects[:], entry.purged) for entry in entries]

	def restore():
		for entry, target, items, flag in saved:
			target[:] = items
			entry.objects = target
			entry.purged = flag

	before = sum(len(entry.objects) for entry in entries)
	elapsed = []
	expected = None
	try:
		for run in (reference, candidate, candidate, reference, reference, candidate):
			restore()
			start = perf_counter()
			run()
			elapsed.append(round((perf_counter() - start) * 1000, 3))
			actual = _signature(entries)
			if expected is None:
				expected = actual
			elif actual != expected:
				raise AssertionError("Расхождение флагов, порядка или идентичности записей")
		after = sum(len(entry.objects) for entry in entries)
		return dict(before=before, after=after, times=elapsed)
	finally:
		restore()
