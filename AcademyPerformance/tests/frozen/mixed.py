"""Опыт с общим memo для смешанной истории. Только для измерений в памяти."""

import io
import pickle
import struct
from time import perf_counter

_BATCH = 4096
_EMPTY_SLOT = pickle.EMPTY_LIST + pickle.MEMOIZE + pickle.POP


def _atomic(value):
	kind = type(value)
	return (
		kind is str
		or kind is int
		or kind is float
		or kind is bytes
		or value is None
		or kind is bool
	)


def _reference(index):
	return b"j" + struct.pack("<I", index)


def _references(data):
	# Второе сохранение списка уже известных пар содержит только GET.
	offset = 0
	while offset < len(data):
		op = data[offset]
		offset += 1
		if op == 0x80:
			offset += 1
		elif op == 0x95:
			offset += 8
		elif op == ord("h"):
			yield _reference(data[offset])
			offset += 1
		elif op == ord("j"):
			yield data[offset - 1 : offset + 4]
			offset += 4
		elif op not in b"]\x94(ae.":
			raise ValueError("Ожидалась ссылка на существующую пару")


class Prefix:
	"""Частный Pickler. До проверки не заменяет ни одной записи в журнале."""

	def __init__(self, worker=None):
		self.worker = worker
		self.states = []
		self.buffer = io.BytesIO()
		self.writer = pickle.Pickler(self.buffer, protocol=5)
		self.sections = []
		self.links = []
		self.plan = bytearray()
		self.offsets = []
		self.count = 0
		self.owner = None
		self.ready = False

	def _emit(self, values):
		start = self.buffer.tell()
		self.writer.dump(values)
		self.sections.append((start, self.buffer.tell()))

	def _reserve(self):
		# В потоке создаются пустые списки. В частном memo их места займут
		# исходные списки, поэтому внешние ссылки получат тот же индекс.
		stubs = [[] for _ in self.states]
		self._emit(stubs)
		memo = self.writer.memo.copy()
		indices = []
		for stub, (state, _) in zip(stubs, self.states):
			index, _ = memo.pop(id(stub))
			indices.append(index)
			memo[id(state)] = (index, state)
		self.writer.memo = memo
		return indices

	def _batch(self, rows):
		atoms = [pair for _, items in rows for pair in items if _atomic(pair[1])]
		self._emit(atoms)
		# Второй проход даёт номера ссылок без копии большого memo.
		start = self.buffer.tell()
		self.writer.dump(atoms.copy())
		refs = iter(_references(self.buffer.getbuffer()[start:].tobytes()))
		self.buffer.seek(start)
		self.buffer.truncate()
		# В повторном dump появился один временный список. Сохраняем
		# его номер memo, но ссылки на элементы будут в плане сборки.
		self.buffer.write(_EMPTY_SLOT)
		for index, items in rows:
			self.plan.extend(_reference(index) + b"(")
			for pair in items:
				if _atomic(pair[1]):
					self.plan.extend(next(refs))
				else:
					self.links.append(pair)
					if self.worker is None:
						self.offsets.append(len(self.plan))
					self.plan.extend(bytes(5))
			self.plan.extend(b"e0")
		if next(refs, None) is not None:
			raise ValueError("Лишняя ссылка")

	def prepare(self, log):
		"""Разделяет подготовку по числу элементов завершённой истории."""
		if self.owner is not None:
			raise RuntimeError("Нужен новый экземпляр")
		self.owner = id(log)
		seen = set()
		work = 0
		for entry in log.log:
			if entry is log.current or not entry.purged:
				continue
			for _, state in entry.objects:
				if type(state) is not list or not state or id(state) in seen:
					continue
				if not all(type(p) is tuple and len(p) == 2 and type(p[0]) is str for p in state):
					continue
				seen.add(id(state))
				self.states.append((state, tuple(state)))
				work += len(state)
				if work >= _BATCH:
					work = 0
					yield
		if not self.states:
			return
		indices = self._reserve()
		yield
		rows = []
		work = 0
		for index, (_, items) in zip(indices, self.states):
			rows.append((index, items))
			self.count += len(items)
			work += len(items)
			if work >= _BATCH:
				self._batch(rows)
				rows = []
				work = 0
				yield
		if rows:
			self._batch(rows)
		self.plan = bytes(self.plan) if self.worker else self.plan
		self.ready = True

	def validate(self, log):
		"""Проверяет журнал и идентичность пар в каждом исходном состоянии."""
		return self.ready and self._matches(log)

	def _matches(self, log):
		if id(log) != self.owner:
			return False
		states = {id(s) for entry in log.log for _, s in entry.objects}
		if self.worker is not None:
			return all(id(row[0]) in states for row in self.states) and self.worker.unchanged(
				self.states
			)
		for state, items in self.states:
			if id(state) not in states or len(state) != len(items):
				return False
			if any(x is not y for x, y in zip(state, items)):
				return False
		return True

	def _join(self, insert, plan):
		# В промежуточных сегментах заменяем STOP на POP той же длины.
		# Счётчик memo сохраняется, а у результата остаётся один PROTO.
		view = self.buffer.getbuffer()
		parts = [pickle.PROTO, bytes([5])]
		offset = 0
		for start, end in self.sections:
			assert view[start : start + 2] == b"\x80\x05" and view[end - 1 : end] == pickle.STOP
			parts.extend((view[offset:start], view[start + 2 : end - 1], pickle.POP))
			offset = end
		assert view[insert : insert + 2] == b"\x80\x05"
		parts.extend((view[offset:insert], plan, view[insert + 2 :]))
		return b"".join(parts)

	def measure(self, obj):
		"""Строит второй поток. При изменении истории результат отбрасывается."""
		times = [perf_counter()]
		if not self.validate(obj[1]):
			return None
		times.append(perf_counter())
		self.ready = False
		self._emit(self.links)
		start = self.buffer.tell()
		self.writer.dump(self.links.copy())
		refs = self.buffer.getbuffer()[start:].tobytes()
		self.buffer.seek(start)
		self.buffer.truncate()
		self.buffer.write(_EMPTY_SLOT)
		insert = self.buffer.tell()
		job = None
		if self.worker and self.links:
			job = self.worker.start(self.plan, refs)
		else:
			for offset, ref in zip(self.offsets, _references(refs), strict=True):
				self.plan[offset : offset + 5] = ref
		try:
			times.append(perf_counter())
			self.writer.dump(obj)
		finally:
			plan = self.worker.finish(job) if job else self.plan
		times.append(perf_counter())
		if not self._matches(obj[1]):
			return None
		data = self._join(insert, plan)
		times.append(perf_counter())
		return data, dict(
			count=self.count,
			links=len(self.links),
			size=len(data),
			ms=[round(1000 * (b - a), 3) for a, b in zip(times, times[1:])],
		)
