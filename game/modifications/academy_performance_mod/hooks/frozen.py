"""Отделение данных автосохранения от живого мира перед выходом из restore."""

import copyreg
import functools
import io
import os
import pickle
import sys
import threading
import time
import types
from contextvars import ContextVar

from .. import diagnostics
from . import containers, page_bytes, replace, save_frames

# Ориентир по проверенной длинной истории. При тех же 400 NPC в свежем
# мире журнал содержит меньше тысячи строк.
_MIN_HISTORY_ROWS = 11_000


def _large_history(log):
	entries = getattr(log, "log", None)
	if type(entries) is not list:
		return False
	rows = 0
	for entry in entries:
		objects = getattr(entry, "objects", None)
		if type(objects) is not list:
			return False
		rows += len(objects)
	return rows >= _MIN_HISTORY_ROWS


class _Container:
	__slots__ = ("kind", "data")

	def __init__(self, kind):
		self.kind = kind

	@property
	def __class__(self):
		# NEWOBJ сверяет класс с первым аргументом редукции. В файле
		# остаётся исходный класс Ren'Py, без зависимости от мода.
		return self.kind

	def __reduce__(self):
		if type(self.data) is dict:
			return copyreg.__newobj__, (self.kind,), None, None, iter(self.data.items())
		return copyreg.__newobj__, (self.kind,), None, iter(self.data)


class _Dictionary(_Container):
	def __reduce__(self):
		if self.kind is dict:
			return dict, (), None, None, iter(self.data)
		return copyreg.__newobj__, (self.kind,), None, None, iter(self.data)


class _Page(_Container):
	"""Переносимая страница использует конструктор игры вместо NEWOBJ."""

	def __reduce__(self):
		state, fields = self.data
		items = fields.items() if type(fields) is dict else fields.data
		return self.kind, (), state, None, iter(items)


class _Reduction:
	__slots__ = ("data",)

	@property
	def __class__(self):
		return self.data[1][0] if self.data[1] else _Reduction

	def __reduce__(self):
		# На повторной попытке записи нужны новые итераторы с начала.
		parts = list(self.data)
		for index in (3, 4):
			if len(parts) > index and parts[index] is not None:
				parts[index] = iter(parts[index])
		return tuple(parts)


def capture(data, api, records, native):
	"""Возвращает копию для Pickler или None при несовместимой форме графа."""
	mapping = api.revertable.RevertableDict
	sequence = api.revertable.RevertableList
	kinds = containers.scan_types(mapping, sequence)
	deleted = getattr(sys.modules.get("renpy.rollback"), "deleted", None)
	cache = getattr(records, "zlib", None)
	processed = 0

	def reduce(value):
		nonlocal processed
		if processed % 256 == 0:
			save_frames.checkpoint()
		processed += 1
		kind = type(value)
		# Имена классов, функций и константы rollback записываются как
		# ссылки на модуль. Состояние их атрибутов в сохранение не входит.
		if kind is type or kind is types.FunctionType or value is deleted:
			return value, None
		if kind is mapping:
			page = records._page(value)
			if page is not None:
				# Штатный _reduce создаёт итератор по этому же словарю.
				# Пары понадобятся только в потоке записи. Порядок чтения
				# атрибутов и обращений к кэшу страниц остаётся штатным.
				state = vars(value).copy() or None
				if type(cache) is page_bytes.PageBytes and records.zlib is cache:
					fields = cache.materialize(records, value, page)
				else:
					fields = records._materialize(value, page)
				return _Page(kind), (state, fields)
		if (kind is mapping or kind is sequence) and object.__getstate__(value) is None:
			return _Container(kind), value

		method = copyreg.dispatch_table.get(kind)
		parts = method(value) if method is not None else value.__reduce_ex__(5)
		if type(parts) is not tuple or not 2 <= len(parts) <= 6:
			return None
		# Оболочка связанного метода не является вызываемой фабрикой.
		# Оставляем такие редукции штатному Pickler в потоке игры.
		if type(parts[0]) is not type and type(parts[0]) is not types.FunctionType:
			return None
		if len(parts) == 6 and parts[5] is not None and type(parts[5]) is not types.FunctionType:
			return None
		parts = list(parts)
		for index in (3, 4):
			if len(parts) > index and parts[index] is not None:
				parts[index] = list(parts[index])
		return _Reduction(), tuple(parts)

	result = []
	if native(data, kinds, reduce, _Dictionary, result) != 1:
		diagnostics.warn(api.write_log, "autosave capture fallback", TypeError())
		return None
	return result[0]


class _Stream(io.BytesIO):
	def write(self, block):
		# C Pickler удерживает GIL между блоками протокола 5.
		# На границе блоков даём основному потоку возможность продолжить.
		size = super().write(block)
		time.sleep(0.001)
		return size


def _encode(graph):
	stream = _Stream()
	writer = pickle.Pickler(stream, protocol=5)
	writer.dispatch_table = {}
	writer.dump(graph)
	return stream.getvalue()


class PendingRecord:
	"""Готовит log до штатной подписи и записи. Ошибки обрабатывает очередь игры."""

	def __init__(self, record, graph):
		self.record = record
		self.graph = graph

	def write_file(self, filename):
		"""Сериализует снимок один раз для всех слотов и повторных попыток."""
		if self.graph is not None:
			# До сжатия архива отпускаем memo вместе с временными копиями.
			start = time.perf_counter() if diagnostics._enabled else None
			self.record.log = _encode(self.graph)
			self.graph = None
			if start is not None:
				diagnostics.stats["autosave_encoded"] += 1
				diagnostics.stats["autosave_encode_ms"] += (time.perf_counter() - start) * 1000
		return self.record.write_file(filename)


def install(api, cleanup, saves, native, records):
	"""Разрешает фоновую запись только штатной очереди автоматических слотов."""
	mode = os.environ.get("ACADEMY_NPC_BACKGROUND_SAVE", "auto")
	if mode not in ("1", "auto"):
		return None
	original = saves.save_slots
	if getattr(original, "__globals__", None) is not vars(saves):
		return None
	active = ContextVar("academy_auto_record", default=None)
	freeze = diagnostics.measure_ui(api.write_log, "autosave capture", capture)

	def select(data):
		# До complete текущие изменения находятся в mutated. Считаем
		# строки только после завершения подготовки и очистки журнала.
		if mode != "1" and not _large_history(data[1]):
			return None
		graph = freeze(data, api, records, native)
		save_frames.checkpoint()
		return graph

	@functools.wraps(original)
	def slots(renpy, slots, *args, **kwargs):
		eligible = (
			not renpy.emscripten
			and type(slots) in (tuple, list)
			and slots
			and all(slot in saves._AUTOSAVE_PRIORITIES for slot in slots)
			and threading.current_thread() is threading.main_thread()
		)
		token = active.set([] if eligible else None)
		try:
			return original(renpy, slots, *args, **kwargs)
		finally:
			active.reset(token)

	replace(cleanup, saves, "save_slots", slots)
	return active, select
