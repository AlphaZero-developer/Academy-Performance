"""Проверка каталогов внешности в пределах одной сверки ресурсов персонажа."""

import functools
import os
import unicodedata

from .. import diagnostics
from . import replace

_BATCH = object()


class _Search:
	def __init__(self, loader, config):
		self.loader = loader
		self.config = config
		self.missing = {}

	def __getattr__(self, name):
		return getattr(self.loader, name)

	def transpath(self, name):
		# loader.transpath ещё раз применяет lower_map к полученному имени.
		key = unicodedata.normalize("NFC", name.lower())
		path = self.loader.lower_map.get(key, name)
		if not path.startswith(("character/npc/", "images/character/npc/")):
			return self.loader.transpath(name)
		if "\\" in path or ":" in path or ".." in path.split("/"):
			return self.loader.transpath(name)

		root = path.partition("npc/")[0] + "npc"
		if root not in self.missing:
			self.missing[root] = self._missing(root)
		if self.missing[root]:
			return None
		return self.loader.transpath(name)

	def _missing(self, root):
		for folder in self.config.searchpath:
			try:
				os.stat(os.path.join(self.config.basedir, folder, root))
			except FileNotFoundError:
				continue
			except OSError:
				return False
			return False
		return True


def install(api, cleanup, loading, loader):
	"""Оставляет исходные проверки перевода, архива и версии файла."""
	original = loading._path_version
	resolve = loader.transpath
	if getattr(original, "__globals__", None) is not vars(loading) or getattr(
		resolve, "__globals__", None
	) is not vars(loader):
		return

	@functools.wraps(original)
	def version(path, provider, config, thumbnails, stamps):
		if provider is loader and provider.transpath is resolve and not config.force_archives:
			# Игра сама создаёт новый stamps при каждом вызове _assets.
			# Между репликами ничего о наличии файлов не запоминаем.
			search = stamps.get(_BATCH)
			if search is None:
				search = stamps[_BATCH] = _Search(provider, config)
			provider = search
		return original(path, provider, config, thumbnails, stamps)

	replace(cleanup, loading, "_path_version", version)
	check = diagnostics.measure_ui(api.write_log, "NPC assets", loading._assets)
	if check is not loading._assets:
		replace(cleanup, loading, "_assets", check)
