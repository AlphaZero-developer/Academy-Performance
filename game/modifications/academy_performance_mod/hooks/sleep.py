"""Полоса сна показывает минуты, обработанные симуляцией."""

import functools
from contextvars import ContextVar

from .. import diagnostics
from . import replace

_drawing = ContextVar("academy_sleep_progress", default=None)


def install(api, cleanup, runtime):
	"""Подключает штатные сессии сна до отключения мода. Пропуск остаётся игре."""
	session = runtime.SleepSession
	widget = runtime.SleepProgress
	progress = session.progress
	render = widget.render
	for method in (session.commit, progress, render):
		if getattr(method, "__globals__", None) is not vars(runtime):
			return

	@functools.wraps(progress)
	def visible(self, now=None):
		if _drawing.get() is self:
			return self.applied
		return progress(self, now)

	@functools.wraps(render)
	def draw(self, *args, **kwargs):
		token = _drawing.set(self.session)
		try:
			return render(self, *args, **kwargs)
		finally:
			_drawing.reset(token)

	commit = session.commit
	replace(cleanup, session, "commit", diagnostics.measure_ui(api.write_log, "sleep", commit))
	replace(cleanup, session, "progress", visible)
	replace(cleanup, widget, "render", draw)
