"""Адаптеры игрового окружения."""


def replace(cleanup, owner, name, hook):
	"""Восстанавливает только собственную обёртку, сохраняя более поздние изменения."""
	original = getattr(owner, name)

	def restore():
		if getattr(owner, name, None) is hook:
			setattr(owner, name, original)

	setattr(owner, name, hook)
	cleanup.callback(restore)
