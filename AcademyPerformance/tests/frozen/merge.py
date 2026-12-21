"""Вызовы исследовательской DLL. Данные не передаются в игровые слоты."""

import ctypes


class Merge:
	"""Проверка под GIL и однократное ожидание отдельного рабочего потока."""

	def __init__(self, path):
		self.api = ctypes.PyDLL(str(path))
		self.api.unchanged.argtypes = [ctypes.py_object]
		self.api.unchanged.restype = ctypes.c_int
		self.api.finish.argtypes = [ctypes.c_void_p]
		self.api.finish.restype = ctypes.py_object
		self.api.start_merge.argtypes = [ctypes.c_char_p, ctypes.c_size_t] * 2
		self.api.start_merge.restype = ctypes.c_void_p

	def unchanged(self, states):
		"""Проверяет только внутренние списки и кортежи снимка."""
		return bool(self.api.unchanged(states))

	def start(self, plan, refs):
		"""Копирует готовые байты. На случай отказа оставляет оригинальный поток."""
		job = self.api.start_merge(plan, len(plan), refs, len(refs))
		if not job:
			raise RuntimeError("Не удалось запустить сборку")
		return job

	def finish(self, job):
		"""Возвращает последовательность ссылок или отклоняет неизвестную команду."""
		result = self.api.finish(job)
		if not result:
			raise ValueError("Неподдерживаемая последовательность ссылок")
		return result
