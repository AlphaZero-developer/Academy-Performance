"""Стенд скалярных пар. Не подключается к пути записи сохранений."""

import ctypes
import pickle
from pathlib import Path
from time import perf_counter

_ATOMS = (int, float, str, bool, type(None))


def _library():
	dll = ctypes.PyDLL(str(Path(__file__).with_name("frozen_lab.dll")))
	dll.start.argtypes = [ctypes.py_object, ctypes.POINTER(ctypes.py_object)]
	dll.start.restype = ctypes.c_void_p
	dll.finish.argtypes = [ctypes.c_void_p]
	dll.finish.restype = ctypes.py_object
	return dll


def _check(dll, types):
	pair = ("пример", -4)
	source = [pair, pair, (pair[0], None), (True, False), (1.5, 2**60)]
	job = dll.start(source, types)
	assert job
	expected = source[:]
	source.clear()
	result = pickle.loads(dll.finish(job))
	assert result == expected and result[0] is result[1]
	assert result[0][0] is result[2][0]
	for unsupported in [[([], None)], [(2**70, 0)], [1], [(1,)]]:
		assert not dll.start(unsupported, types)


def measure(pickler):
	"""Оценивает выделение пар отдельно от захвата, запуска и ожидания потока."""
	dll = _library()
	types = (ctypes.py_object * 8)(list, tuple, str, int, float, None, True, False)
	_check(dll, types)
	started = perf_counter()
	pairs = [
		obj
		for _, obj in pickler.memo.copy().values()
		if type(obj) is tuple
		and len(obj) == 2
		and type(obj[0]) in _ATOMS
		and type(obj[1]) in _ATOMS
	]
	selection = perf_counter() - started
	times = []
	for _ in range(3):
		started = perf_counter()
		original = pickle.dumps(pairs, protocol=5)
		capture = perf_counter()
		job = dll.start(pairs, types)
		if not job:
			raise ValueError("Неподдерживаемая пара")
		worker = perf_counter()
		output = dll.finish(job)
		end = perf_counter()
		restored = pickle.loads(output)
		assert restored == pairs
		assert all(type(a) is type(b) for x, y in zip(pairs, restored) for a, b in zip(x, y))
		times.append(
			[round(1000 * t, 3) for t in (capture - started, worker - capture, end - worker)]
		)
	return dict(
		pairs=len(pairs),
		selection_ms=selection * 1000,
		times=times,
		sizes=[len(original), len(output)],
	)
