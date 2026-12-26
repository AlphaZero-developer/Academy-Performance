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
from . import page_bytes, replace, save_frames

# В тестовом слоте даже при 120 NPC семь тысяч строк журнала содержат
# больше 340 тысяч элементов. Один счётчик строк недооценивает такой снимок.
_MIN_HISTORY_ROWS = 11_000
_MIN_HISTORY_ITEMS = 300_000
_waiting_for_saves = False


def _dense_history(groups):
	# Pickler запоминает общий список один раз. Для оценки достаточно
	# размеров уникальных списков, сами поля и значения не читаем.
	seen = set()
	items = 0
	for rows in groups:
		for row in rows:
			if type(row) is not tuple or len(row) != 2:
				continue
			state = row[1]
			if type(state) is not list or not state:
				continue
			identity = id(state)
			if identity in seen:
				continue
			seen.add(identity)
			items += len(state)
			if items >= _MIN_HISTORY_ITEMS:
				return True
	return False


def _large_history(log):
	entries = getattr(log, "log", None)
	if type(entries) is not list:
		return False
	rows = 0
	groups = []
	for entry in entries:
		objects = getattr(entry, "objects", None)
		if type(objects) is not list:
			return False
		if objects:
			groups.append(objects)
		rows += len(objects)
	return rows >= _MIN_HISTORY_ROWS or _dense_history(groups)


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


def capture(data, api, records):
	"""Возвращает копию для Pickler или None при несовместимой форме графа."""
	mapping = api.revertable.RevertableDict
	sequence = api.revertable.RevertableList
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
		if kind is type or kind is types.FunctionType or value is deleted or value is getattr:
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
			# Каждая оболочка остаётся самостоятельной в memo. Пустой итератор
			# при записи не требует отдельного списка для хранения элементов.
			if kind is sequence and not list.__len__(value):
				return _Container(kind), ()
			return _Container(kind), value

		method = copyreg.dispatch_table.get(kind)
		parts = method(value) if method is not None else value.__reduce_ex__(5)
		if type(parts) is not tuple or not 2 <= len(parts) <= 6:
			return None
		# Для метода SpriteManager штатный pickle сохраняет getattr и пару
		# (владелец, имя). Владелец проходит тот же обход и memo, что и сцена.
		# Привязка метода происходит только при загрузке сохранения.
		if kind is types.MethodType and method is None and parts[0] is getattr:
			return _Reduction(), parts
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

	try:
		return _copy_graph(data, reduce)
	except (TypeError, ValueError, RecursionError, AttributeError) as error:
		diagnostics.warn(api.write_log, "autosave capture fallback", error)
		return None


_SCALARS = frozenset((type(None), str, bytes, bool, int, float, complex))


def _copy_graph(root, reduce):
	"""Сохраняет циклы и удерживает временные аргументы редукций до конца обхода."""
	memo = {}
	sources = []

	def visit(value):
		kind = type(value)
		if kind in _SCALARS:
			return value
		if kind is tuple and len(value) == 2 and type(value[0]) is str and type(value[1]) in _SCALARS:
			return value
		key = id(value)
		if key in memo:
			return memo[key]
		sources.append(value)
		if len(sources) % 512 == 0:
			save_frames.checkpoint()
		if kind is tuple:
			return memo.setdefault(key, tuple(map(visit, value)))
		shell = None
		if kind is not dict and kind is not list:
			parts = reduce(value)
			if parts is None:
				raise TypeError("unsupported reduction")
			shell, state = parts
			memo[key] = shell
			if state is not value:
				if state is not None:
					shell.data = visit(state)
				return shell
		if isinstance(value, list):
			items = list.copy(value)
			memo[key] = items if shell is None else shell
			# В длинных журналах преобладают неизменяемые пары. Проверяем
			# их здесь, чтобы не создавать кадр рекурсии на каждое поле.
			scalars = _SCALARS
			for item in items:
				if type(item) is tuple:
					if len(item) == 2 and type(item[0]) is str and type(item[1]) in scalars:
						continue
				elif type(item) in scalars:
					continue
				items[:] = [
					child if type(child) in scalars or (
						type(child) is tuple and len(child) == 2
						and type(child[0]) is str and type(child[1]) in scalars
					) else visit(child)
					for child in items
				]
				break
		else:
			# Пользовательские ключи нельзя повторно хешировать при захвате.
			if not dict.__len__(value):
				items = {}
				memo[key] = items if shell is None else shell
			elif not all(type(k) in _SCALARS for k in dict.__iter__(value)):
				shell = memo[key] = _Dictionary(kind)
				items = list(dict.items(value))
				for i, pair in enumerate(items):
					items[i] = visit(pair)
			else:
				items = dict.copy(value) if kind is dict else dict(dict.items(value))
				memo[key] = items if shell is None else shell
				for field, item in items.items():
					if type(item) not in _SCALARS:
						items[field] = visit(item)
		if shell is None:
			return items
		shell.data = items
		return shell

	try:
		return visit(root)
	finally:
		memo.clear()
		sources.clear()


def _blocking_flush(original, log):
	wait = diagnostics.measure_ui(log, "save queue wait", original)

	@functools.wraps(original)
	def flush(yield_callback=None, *args, **kwargs):
		global _waiting_for_saves
		if yield_callback is not None or threading.current_thread() is not threading.main_thread():
			return original(yield_callback, *args, **kwargs)

		# При загрузке и выходе игра ждёт Queue.join без обработки кадров.
		# Флаг читает поток записи под тем же GIL, поэтому ContextVar не подходит.
		previous = _waiting_for_saves
		_waiting_for_saves = True
		try:
			return wait(None, *args, **kwargs)
		finally:
			_waiting_for_saves = previous

	return flush


class _Stream(io.BytesIO):
	def write(self, block):
		# C Pickler удерживает GIL между блоками протокола 5.
		# На границе блоков даём основному потоку возможность продолжить.
		size = super().write(block)
		if not _waiting_for_saves:
			time.sleep(0.001)
		return size


def _encode(graph):
	stream = _Stream()
	writer = pickle.Pickler(stream, protocol=5)
	# Оболочки принадлежат снимку. Для них можно сразу вызвать редукцию
	# без поиска __reduce_ex__ у каждого объекта. Общий copyreg не меняем.
	writer.dispatch_table = {
		_Container: _Container.__reduce__,
		_Dictionary: _Dictionary.__reduce__,
		_Page: _Page.__reduce__,
		_Reduction: _Reduction.__reduce__,
	}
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


def install(api, cleanup, saves, records):
	"""Разрешает фоновую запись только штатной очереди автоматических слотов."""
	mode = os.environ.get("ACADEMY_NPC_BACKGROUND_SAVE", "auto")
	if mode not in ("1", "auto"):
		return None
	original = saves.save_slots
	if getattr(original, "__globals__", None) is not vars(saves):
		return None
	active = ContextVar("academy_auto_record", default=None)
	large = diagnostics.measure_ui(api.write_log, "autosave history", _large_history)
	freeze = diagnostics.measure_ui(api.write_log, "autosave capture", capture)

	def select(data):
		# До complete текущие изменения находятся в mutated. Считаем
		# строки только после завершения подготовки и очистки журнала.
		if mode != "1" and not large(data[1]):
			return None
		graph = freeze(data, api, records)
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
	flush = getattr(saves, "flush_saves", None)
	if getattr(flush, "__globals__", None) is vars(saves):
		replace(cleanup, saves, "flush_saves", _blocking_flush(flush, api.write_log))
	return active, select
