"""Адаптеры игрового окружения."""


def replace(cleanup, owner, name, hook):
	"""Восстанавливает только собственную обёртку, сохраняя более поздние изменения."""
	original = getattr(owner, name)

	def restore():
		if getattr(owner, name, None) is hook:
			setattr(owner, name, original)

	setattr(owner, name, hook)
	cleanup.callback(restore)


def known_source(module, digests):
	"""Сверяет исходник из файловой системы или штатного загрузчика ресурсов."""
	import hashlib
	import os

	filename = getattr(module, "__file__", None)
	if not isinstance(filename, str):
		return False
	if filename.endswith((".pyc", ".pyo")):
		filename = filename[:-1]
	if not filename.endswith(".py"):
		return False
	try:
		if filename.startswith("$game/"):
			reader = getattr(getattr(module, "__loader__", None), "get_data", None)
			if not reader:
				return False
			source = reader(filename)
		else:
			with open(os.fspath(filename), "rb") as stream:
				source = stream.read()
	except (ImportError, OSError, TypeError, ValueError):
		return False
	return hashlib.sha256(source).hexdigest() in digests
