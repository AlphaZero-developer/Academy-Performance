"""Повторное чтение сжатых страниц без удержания распакованных объектов."""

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

	def __init__(self, log):
		self._owner = threading.main_thread()
		self._entries = OrderedDict()
		self._size = 0
		self._remember = diagnostics.measure_ui(log, "page cache insert", self._remember)
		self._read = diagnostics.measure_ui(log, "page cache lookup", self._read)

	def __getattr__(self, name):
		return getattr(zlib, name)

	def clear(self):
		"""Освобождает байты предыдущего мира при загрузке или отключении."""
		self._entries.clear()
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


def install(api, cleanup, records):
	"""Подключает кэш только в модуле страниц, не меняя общий модуль zlib."""
	if records is None or getattr(records, "zlib", None) is not zlib:
		return
	for name in ("_base", "_pack"):
		if getattr(getattr(records, name, None), "__globals__", None) is not vars(records):
			return

	cache = PageBytes(api.write_log)
	replace(cleanup, records, "zlib", cache)
	cleanup.callback(cache.clear)
	callbacks = api.config.after_load_callbacks
	callbacks.append(cache.clear)

	def remove():
		if cache.clear in callbacks:
			callbacks.remove(cache.clear)

	cleanup.callback(remove)
