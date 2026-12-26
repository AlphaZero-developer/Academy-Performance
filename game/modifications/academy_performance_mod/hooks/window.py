"""Поддержка очереди сообщений SDL при простое окна Ren'Py."""

import functools
import sys
import time

from . import replace

HEARTBEAT_SECONDS = 1.0
PUMP_INTERVAL_SECONDS = 0.1


def install(api, cleanup):
	"""Включает обработку очереди до закрытия переданного ExitStack."""
	pump = getattr(getattr(api.display.core.pygame, "event", None), "pump", None)
	if not pump:
		return
	callbacks = api.config.periodic_callbacks
	if any(getattr(fn, "_ap_window", False) for fn in callbacks):
		return
	next_post = 0.0

	def heartbeat():
		nonlocal next_post
		now = time.monotonic()
		if now >= next_post:
			next_post = now + HEARTBEAT_SECONDS
			if getattr(api.game.interface, "started", False):
				pump()

	heartbeat._ap_window = True
	callbacks.append(heartbeat)
	cleanup.callback(_remove_heartbeat, callbacks, heartbeat)
	_prepare_screens(api, cleanup)


def _remove_heartbeat(callbacks, heartbeat):
	if heartbeat in callbacks:
		callbacks.remove(heartbeat)


def _prepare_screens(api, cleanup):
	# При загрузке до первого кадра периодические вызовы ещё не идут.
	# Между экранами обновляем очередь событий.
	# Сами события по-прежнему читает только Ren'Py.
	slast = sys.modules.get("renpy.sl2.slast")
	if slast is None:
		return
	screen = slast.SLScreen
	original = screen.prepare_screen
	if getattr(original, "_ap_window", False):
		return
	pump = api.display.core.pygame.event.pump
	next_poll = 0.0

	@functools.wraps(original)
	def prepare(self):
		nonlocal next_poll
		now = time.monotonic()
		if now >= next_poll and getattr(api.game.interface, "started", False):
			next_poll = now + PUMP_INTERVAL_SECONDS
			pump()
		return original(self)

	prepare._ap_window = True
	replace(cleanup, screen, "prepare_screen", prepare)
