"""Поддержка очереди сообщений Windows при простое окна Ren'Py."""

import ctypes
import functools
import sys
import time

from . import replace

WM_NULL = 0
HEARTBEAT_SECONDS = 1.0
PUMP_INTERVAL_SECONDS = 0.1


def install(api, cleanup):
	"""Включает обработку очереди до закрытия переданного ExitStack."""
	if sys.platform != "win32":
		return

	callbacks = api.config.periodic_callbacks
	if any(getattr(fn, "_ap_window", False) for fn in callbacks):
		return

	# SDL может продолжать выдавать таймеры, пока Windows уже считает
	# окно зависшим. WM_NULL проходит через очередь потока без ввода.
	thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
	post = ctypes.windll.user32.PostThreadMessageW
	next_post = 0.0

	def heartbeat():
		nonlocal next_post
		now = time.monotonic()
		if now >= next_post:
			next_post = now + HEARTBEAT_SECONDS
			# До следующего опроса SDL сообщение остаётся в очереди.
			# Если игровой цикл остановлен, новых сообщений не будет.
			post(thread_id, WM_NULL, 0, 0)

	heartbeat._ap_window = True
	callbacks.append(heartbeat)
	cleanup.callback(_remove_heartbeat, callbacks, heartbeat)
	_prepare_screens(api, cleanup)


def _remove_heartbeat(callbacks, heartbeat):
	if heartbeat in callbacks:
		callbacks.remove(heartbeat)


def _prepare_screens(api, cleanup):
	# При загрузке до первого кадра периодические вызовы ещё не идут.
	# Между экранами даём SDL перенести сообщения Windows в свою очередь.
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
