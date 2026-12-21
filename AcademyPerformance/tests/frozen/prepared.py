"""Опыт с последовательными порциями одного Pickler. Только для изолированного стенда."""

import io
import pickle
from time import perf_counter

_ATOMS = (str, int, float, bytes, type(None), bool)
_CHUNK = 4096
_LIMIT = 400_000


def _pair(item):
	return (
		type(item) is tuple and len(item) == 2 and type(item[0]) is str and type(item[1]) in _ATOMS
	)


class Prefix:
	"""Одноразовый префикс. Из журнала удерживает только неизменяемые пары."""

	def __init__(self):
		self.buffer = io.BytesIO()
		self.writer = pickle.Pickler(self.buffer, protocol=5)
		self.endpoints = []
		self.sources = []
		self.pairs = []
		self.ready = False
		self.started = False

	def _emit(self, start):
		if start == len(self.pairs):
			return
		self.writer.dump(self.pairs[start:])
		self.endpoints.append(self.buffer.tell())

	def prepare(self, log):
		"""Разделяет отбор и сериализацию по числу просмотренных элементов."""
		if self.started:
			raise RuntimeError("Нужен новый экземпляр")
		self.started = True
		self.owner = id(log)
		start = 0
		inspected = 0
		for entry in log.log:
			if entry is log.current or not entry.purged:
				continue
			for _, state in entry.objects:
				if type(state) is not list:
					continue
				offset = len(self.pairs)
				for item in state:
					inspected += 1
					if _pair(item):
						if len(self.pairs) >= _LIMIT:
							return
						self.pairs.append(item)
					if inspected == _CHUNK:
						self._emit(start)
						start = len(self.pairs)
						inspected = 0
						yield
				if offset < len(self.pairs):
					self.sources.append((id(state), offset, len(self.pairs)))
		self._emit(start)
		self.ready = bool(self.pairs)

	def validate(self, log):
		"""Проверяет идентичность, не вызывая сравнение изменяемых значений."""
		if not self.ready or id(log) != self.owner:
			return False
		states = {id(s): s for entry in log.log for _, s in entry.objects if type(s) is list}
		for identity, start, stop in self.sources:
			state = states.get(identity)
			if state is None:
				return False
			index = start
			for item in state:
				if item is self.pairs[index]:
					index += 1
					if index == stop:
						break
			if index != stop:
				return False
		return True

	def _join(self):
		# В каждом сегменте PROTO и STOP. У промежуточного сегмента POP
		# удаляет список со стека, сохраняя общую нумерацию memo.
		raw = self.buffer.getbuffer()
		parts = []
		start = 0
		for end in self.endpoints:
			assert raw[end - 1 : end + 2] == b".\x80\x05"
			parts.extend((raw[start : end - 1], pickle.POP))
			start = end + 2
		parts.append(raw[start:])
		return b"".join(parts)

	def measure(self, obj):
		"""При несовпадении источника возвращает None до сериализации объекта."""
		start = perf_counter()
		if not self.validate(obj[1]):
			return None
		self.ready = False
		verified = perf_counter()
		self.writer.dump(obj)
		dumped = perf_counter()
		data = self._join()
		elapsed = (verified - start, dumped - verified, perf_counter() - dumped)
		return data, dict(
			count=len(self.pairs), size=len(data), ms=[round(1000 * t, 3) for t in elapsed]
		)
