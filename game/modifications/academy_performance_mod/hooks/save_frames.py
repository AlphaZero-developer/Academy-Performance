"""Показ отделённой сцены между порциями подготовки автосохранения."""

import gc
import time
from contextvars import ContextVar

from .. import diagnostics

_active = ContextVar("academy_save_frames", default=None)
_BUDGET = 0.024


def _draw(display, frame):
	display.draw.draw_screen(frame)


def _present(api, view):
	# Обычный Interface.draw_screen запускает per_frame экранов. До restore
	# доступна только отделённая сцена, без действий и обработки ввода.
	interface = api.game.interface
	display = api.display
	previous = interface.frame_time
	try:
		display.core.pygame.event.pump()
		interface.frame_time = display.core.get_time()
		display.render.check_redraws()
		frame = view.render(api.config.screen_width, api.config.screen_height, 0, 0)
		_draw(display, frame)
	finally:
		interface.frame_time = previous
		interface.force_redraw = True


class _Frames:
	def __init__(self, api, view, present):
		self.api = api
		self.view = view
		self.present = present
		self.deadline = time.perf_counter() + _BUDGET

	def step(self, force=False):
		if self.view is None or (not force and time.perf_counter() < self.deadline):
			return
		view = self.view
		self.view = None
		try:
			self.present(self.api, view)
		except Exception as error:
			diagnostics.warn(self.api.write_log, "save presentation", error)
			return
		self.view = view
		self.deadline = time.perf_counter() + _BUDGET


def checkpoint():
	"""Даёт отрисовать кадр только в области текущего автоматического слота."""
	frames = _active.get()
	if frames is not None:
		frames.step()


def _young_due():
	# Даём одну отсрочку старшему поколению. Следующую сборку снова
	# выбирает CPython, даже если автосохранения идут без обычных кадров.
	young, middle, _ = gc.get_count()
	limit, interval, _ = gc.get_threshold()
	return limit > 0 and young > limit and middle == interval + 1


def build(api, presentation, runtime):
	"""Возвращает обёртку подготовки записи для штатного показа Academy Life."""
	present = diagnostics.measure_ui(api.write_log, "save frame", _present)
	collect = diagnostics.measure_ui(api.write_log, "save young objects", gc.collect)

	def run(prepare, pause_gc, *args, **kwargs):
		try:
			if (
				_active.get() is not None or runtime.active() or not runtime._can_yield()
				or presentation._view is not None or presentation._root is None
				or presentation._pending or presentation._pending_scrolls
				or api.game.interface.fullscreen_video
			):
				view = None
			else:
				view = presentation.capture(api, api.game.interface.surftree)
				presentation.release(view)
		except Exception as error:
			diagnostics.warn(api.write_log, "save presentation", error)
			view = None
		if view is None or not view.live_count:
			return prepare(*args, **kwargs)

		frames = _Frames(api, view, present)
		token = _active.set(frames)
		try:
			record = prepare(*args, **kwargs)
			# До возврата prepare в мире могут находиться временные поля.
			# Сборка с финализаторами допустима только после штатного restore.
			if pause_gc and frames.view is not None and _young_due():
				frames.step(force=True)
				collect(0)
			frames.step()
			return record
		finally:
			_active.reset(token)

	return run
