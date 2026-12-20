"""Время ответа собственного окна Win32 во время загрузки и смены локации."""

import ctypes
import os
import threading
import time
from pathlib import Path

WM_NULL = 0
IDLE_SECONDS = 65
PROBE_TIMEOUT_MS = 250
user = ctypes.windll.user32
path = Path(__file__).with_name(os.environ["UI_TAG"] + ".txt")
start = time.perf_counter()
phase = "load"
deadline = None


def log(*args):
	with path.open("a", encoding="utf8") as file:
		print(round(time.perf_counter() - start, 3), *args, file=file)


def probe():
	handles = []

	def collect(window, arg):
		pid = ctypes.c_ulong()
		user.GetWindowThreadProcessId(window, ctypes.byref(pid))
		if pid.value == os.getpid():
			name = ctypes.create_unicode_buffer(256)
			user.GetClassNameW(window, name, 256)
			if name.value == "SDL_app":
				handles.append(window)
		return True

	callback = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)(collect)
	while not handles:
		time.sleep(0.05)
		user.EnumWindows(callback, 0)
	window = handles[0]
	log("window", window)
	if os.getenv("QA_IDLE"):
		while user.IsWindow(window):
			# SendMessageTimeout сам пробуждает окно и искажает результат.
			log(phase, user.IsHungAppWindow(window), user.IsWindowVisible(window))
			time.sleep(0.25)
		return
	while user.IsWindow(window):
		sent_at = time.perf_counter()
		responded = user.SendMessageTimeoutW(window, WM_NULL, 0, 0, 0, PROBE_TIMEOUT_MS, None)
		elapsed = time.perf_counter() - sent_at
		log(phase, responded, round(elapsed, 3), user.IsHungAppWindow(window))
		time.sleep(0.12)


def setup(api):
	global engine
	engine = api
	threading.Thread(target=probe, daemon=True).start()


def tick():
	global deadline, phase
	now = time.perf_counter()
	if deadline is None:
		log("first")
		if os.getenv("QA_IDLE"):
			phase = "idle"
			log(
				"enabled",
				any(getattr(fn, "_ap_window", False) for fn in engine.config.periodic_callbacks),
			)
			deadline = now + IDLE_SECONDS
			return
		deadline = now + 1
	elif now > deadline:
		deadline = now + 3
		if phase == "load":
			phase = "park"
			engine.jump("park1")
		elif phase == "park":
			phase = "save"
			engine.save("qa-response")
			log("saved")
		else:
			log("end")
			engine.quit()
