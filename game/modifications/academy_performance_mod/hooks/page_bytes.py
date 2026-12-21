"""Повторное чтение сжатых страниц без удержания распакованных объектов."""

import pickle
import threading
import zlib
from collections import OrderedDict

from .. import diagnostics
from . import replace

# В тестовом мире на 400 NPC обе версии страниц занимают около 1 МиБ.
_MAX_BYTES = 2 * 1024 * 1024
_MAX_ENTRIES = 1024


class PageBytes:
	"""Хранит только неизменяемые вход и выход штатного zlib.compress."""

	def __init__(self, log, base):
		self._base = base
		self._owner = threading.main_thread()
		self._entries = OrderedDict()
		self._sizes = {}
		self._size = 0
		self._remember = diagnostics.measure_ui(log, "page cache insert", self._remember)
		self._read = diagnostics.measure_ui(log, "page cache lookup", self._read)

	def __getattr__(self, name):
		return getattr(zlib, name)

	def clear(self):
		"""Освобождает байты предыдущего мира при загрузке или отключении."""
		self._entries.clear()
		self._sizes.clear()
		self._size = 0

	def compress(self, data, *args, **kwargs):
		"""Сохраняет вход после успешного сжатия, не меняя формат страницы."""
		blob = zlib.compress(data, *args, **kwargs)
		if (
			type(data) is bytes
			and len(args) == 1
			and type(args[0]) is int
			and args[0] == 1
			and not kwargs
			and self._owner is threading.current_thread()
		):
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
			self._sizes.pop(key, None)
			self._size -= len(key) + len(value)
		self._entries[blob] = data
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
		):
			return records._materialize(value, page)
		size = self._sizes.get(blob)
		if size is None:
			# Штатный расчёт включает размер каждой строки. Повторно используем
			# его только для канонического pickle из встроенных скаляров.
			result = records._materialize(value, page)
			entry = records._decoded.get(blob)
			if entry is None or type(entry[0]) is not dict:
				return result
			data = entry[0]
			if all(
				type(k) is str and type(v) in (str, int, float, bool, type(None))
				for k, v in data.items()
			) and pickle.dumps(data, protocol=4) == self._entries.get(blob):
				self._sizes[blob] = entry[1]
			return result

		# После вытеснения игра создаёт новые объекты, даже если байты прежние.
		# Сохраняем порядок вытеснения по числу страниц и общему объёму.
		if size <= records._MAX_BYTES:
			data = pickle.loads(self._read(blob))
			records._decoded[blob] = data, size
			records._decoded_bytes += size
			while (
				len(records._decoded) > records._MAX_PAGES
				or records._decoded_bytes > records._MAX_BYTES
			):
				_, (_, expired) = records._decoded.popitem(last=False)
				records._decoded_bytes -= expired
		return records._materialize(value, page)


def install(api, cleanup, records):
	"""Подключает кэш только в модуле страниц, не меняя общий модуль zlib."""
	if records is None or getattr(records, "zlib", None) is not zlib:
		return
	for name in ("_base", "_pack"):
		if getattr(getattr(records, name, None), "__globals__", None) is not vars(records):
			return

	cache = PageBytes(api.write_log, records._base)
	replace(cleanup, records, "zlib", cache)
	cleanup.callback(cache.clear)
	callbacks = api.config.after_load_callbacks
	callbacks.append(cache.clear)

	def remove():
		if cache.clear in callbacks:
			callbacks.remove(cache.clear)

	cleanup.callback(remove)
