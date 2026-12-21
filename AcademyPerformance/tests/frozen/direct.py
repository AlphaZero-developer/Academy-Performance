"""Сравнение единой таблицы ссылок при захвате пар из rollback до dump."""

import ctypes
import io
import pickle
from time import perf_counter


def pairs_from_log(log):
	"""Возвращает только точные неизменяемые пары, сохраняя повторы."""
	for entry in log.log:
		for _, state in entry.objects:
			if type(state) is not list:
				continue
			for pair in state:
				if type(pair) is not tuple or len(pair) != 2 or type(pair[0]) is not str:
					continue
				if type(pair[1]) in (str, int, float, bool, type(None)):
					yield pair


def _memo(pairs):
	# Порядок MEMOIZE соответствует обходу пары слева направо в encode.rs.
	table = {}
	for pair in pairs:
		for item in pair:
			if type(item) is str and id(item) not in table:
				table[id(item)] = len(table), item
		if id(pair) not in table:
			table[id(pair)] = len(table), pair
	return table


def measure(probe, obj):
	"""Собирает альтернативный поток только в памяти тестового процесса."""
	dll = probe._library()
	types = (ctypes.py_object * 8)(list, tuple, str, int, float, None, True, False)
	stream = io.BytesIO()
	pickler = pickle.Pickler(stream, protocol=5)
	started = perf_counter()
	pairs = list(pairs_from_log(obj[1]))
	selected = perf_counter()
	job = dll.start(pairs, types)
	if not job:
		raise ValueError("Неподдерживаемая пара")
	captured = perf_counter()
	try:
		table = _memo(pairs)
		indexed = perf_counter()
		pickler.memo = table
		prepared = perf_counter()
		pickler.dump(obj)
		dumped = perf_counter()
	finally:
		prefix = dll.finish(job)
	body = stream.getvalue()
	assert prefix.endswith(pickle.STOP) and body.startswith(b"\x80\x05")
	# Убираем временный список со стека. Ссылки на пары остаются в memo.
	data = prefix[:-1] + pickle.POP + body[2:]
	end = perf_counter()
	points = [started, selected, captured, indexed, prepared, dumped, end]
	return data, dict(
		count=len(pairs),
		unique=len(table),
		size=len(data),
		ms=[round((b - a) * 1000, 3) for a, b in zip(points, points[1:])],
	)
