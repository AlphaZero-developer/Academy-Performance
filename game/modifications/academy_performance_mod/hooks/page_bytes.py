"""Повторное чтение сжатых страниц без удержания распакованных объектов."""

import pickle
import sys
import threading
import zlib
from collections import OrderedDict

from .. import diagnostics
from . import replace

# На 400 NPC два прохода упаковки после загрузки используют около 2,2 МиБ
# уникальных пар. Оба индекса ссылаются на одни и те же объекты bytes.
_MAX_BYTES = 3 * 1024 * 1024
_MAX_ENTRIES = 1024
_SCALARS = (str, int, float, bool, type(None))


def _page_size(data):
	# В CPython 3.12 точные типы скаляров не имеют заголовка циклического GC.
	# Для dict он входит в размер, поэтому сам словарь измеряем через sys.
	if type(data) is dict and all(type(key) is str for key in data):
		size = sys.getsizeof(data) + sum(map(str.__sizeof__, data))
		for item in data.values():
			kind = type(item)
			if type(kind) is not type or kind not in _SCALARS:
				break
			size += item.__sizeof__()
		else:
			return size, True

	size = sys.getsizeof(data) + sum(
		sys.getsizeof(key) + sys.getsizeof(item) for key, item in data.items()
	)
	return size, False


class PageBytes:
	"""Хранит только неизменяемые вход и выход штатного zlib.compress."""

	def __init__(self, log, records):
		self._base = records._base
		self._materialize = records._materialize
		self._owner = threading.main_thread()
		self._entries = OrderedDict()
		self._compressed = {}
		self._sizes = {}
		self._size = 0
		self._compress = diagnostics.measure_ui(log, "page compression", self._compress)
		self._read = diagnostics.measure_ui(log, "page cache lookup", self._read)
		self._measure = diagnostics.measure_ui(log, "page size", _page_size)

	def __getattr__(self, name):
		return getattr(zlib, name)

	def clear(self):
		"""Освобождает байты предыдущего мира при загрузке или отключении."""
		self._entries.clear()
		self._compressed.clear()
		self._sizes.clear()
		self._size = 0

	def compress(self, data, *args, **kwargs):
		"""Повторно использует результат только для точных байтов и уровня сжатия игры."""
		if (
			type(data) is bytes
			and len(args) == 1
			and type(args[0]) is int
			and args[0] == 1
			and not kwargs
			and self._owner is threading.current_thread()
		):
			return self._compress(data)
		return zlib.compress(data, *args, **kwargs)

	def _compress(self, data):
		blob = self._compressed.get(data)
		if blob is not None:
			self._entries.move_to_end(blob)
			return blob

		blob = zlib.compress(data, 1)
		try:
			self._remember(blob, data)
		except MemoryError:
			self.clear()
		return blob

	def _remember(self, blob, data):
		cost = len(blob) + len(data)
		if cost > _MAX_BYTES:
			return
		if blob in self._entries:
			self._entries.move_to_end(blob)
			return

		while len(self._entries) >= _MAX_ENTRIES or self._size + cost > _MAX_BYTES:
			key, value = self._entries.popitem(last=False)
			self._compressed.pop(value)
			self._sizes.pop(key, None)
			self._size -= len(key) + len(value)
		self._entries[blob] = data
		self._compressed[data] = blob
		self._size += cost

	def decompress(self, data, *args, **kwargs):
		"""Возвращает байты до pickle.loads. Сам словарь заново создаёт игра."""
		if args or kwargs or type(data) is not bytes or self._owner is not threading.current_thread():
			return zlib.decompress(data, *args, **kwargs)
		return self._read(data)

	def _read(self, blob):
		raw = self._entries.get(blob)
		if raw is None:
			return zlib.decompress(blob)
		self._entries.move_to_end(blob)
		return raw

	def materialize(self, records, value, page):
		"""Восстанавливает страницу снимка с прежним учётом памяти в LRU игры."""
		blob = page.blob
		if (
			type(blob) is not bytes or blob not in self._entries
			or blob in records._decoded or threading.current_thread() is not self._owner
			or records.pickle is not pickle or records._base is not self._base
			or records._materialize is not self._materialize
		):
			return records._materialize(value, page)

		# В _materialize порядок задают ключи страницы до её распаковки.
		# Не загружаем pickle второй раз, даже если страница не помещается в LRU.
		result = dict.fromkeys(page.order)
		data = pickle.loads(self._read(blob))
		size = self._sizes.get(blob)
		if size is None:
			size, scalar = self._measure(data)
			if (
				scalar and size <= records._MAX_BYTES
				and pickle.dumps(data, protocol=4) == self._entries.get(blob)
			):
				self._sizes[blob] = size

		# После вытеснения игра создаёт новые объекты, даже если байты прежние.
		# Сохраняем порядок вытеснения по числу страниц и общему объёму.
		if size <= records._MAX_BYTES:
			records._decoded[blob] = data, size
			records._decoded_bytes += size
			while (
				len(records._decoded) > records._MAX_PAGES
				or records._decoded_bytes > records._MAX_BYTES
			):
				_, (_, expired) = records._decoded.popitem(last=False)
				records._decoded_bytes -= expired

		result.update(data)
		result.update(dict.items(value))
		for key in page.deleted:
			if not dict.__contains__(value, key):
				result.pop(key, None)
		return result


def install(api, cleanup, records):
	"""Подключает кэш только в модуле страниц, не меняя общий модуль zlib."""
	if records is None or getattr(records, "zlib", None) is not zlib:
		return
	for name in ("_base", "_pack", "_materialize"):
		if getattr(getattr(records, name, None), "__globals__", None) is not vars(records):
			return

	cache = PageBytes(api.write_log, records)
	replace(cleanup, records, "zlib", cache)
	cleanup.callback(cache.clear)
	callbacks = api.config.after_load_callbacks
	callbacks.append(cache.clear)

	def remove():
		if cache.clear in callbacks:
			callbacks.remove(cache.clear)

	cleanup.callback(remove)
