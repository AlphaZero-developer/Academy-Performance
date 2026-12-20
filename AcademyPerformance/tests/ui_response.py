"""Время ответа собственного окна Win32 во время загрузки и смены локации."""

import ctypes
import os
import threading
import time
from pathlib import Path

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

	def collect(h, arg):
		pid = ctypes.c_ulong()
		user.GetWindowThreadProcessId(h, ctypes.byref(pid))
		if pid.value == os.getpid():
			name = ctypes.create_unicode_buffer(256)
			user.GetClassNameW(h, name, 256)
			if name.value == "SDL_app":
				handles.append(h)
		return True

	callback = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)(collect)
	while not handles:
		time.sleep(0.05)
		user.EnumWindows(callback, 0)
	h = handles[0]
	log("window", h)
	if os.getenv("QA_IDLE"):
		while user.IsWindow(h):
			# SendMessageTimeout сам пробуждает окно и искажает результат.
			log(phase, user.IsHungAppWindow(h), user.IsWindowVisible(h))
			time.sleep(0.25)
		return
	while user.IsWindow(h):
		t = time.perf_counter()
		ok = user.SendMessageTimeoutW(h, 0, 0, 0, 0, 250, None)
		dt = time.perf_counter() - t
		log(phase, ok, round(dt, 3), user.IsHungAppWindow(h))
		time.sleep(0.12)


def setup(api):
	global r
	r = api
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
				any(getattr(fn, "_ap_window", False) for fn in r.config.periodic_callbacks),
			)
			deadline = now + 65
			return
		deadline = now + 1
	elif now > deadline:
		deadline = now + 3
		if phase == "load":
			phase = "park"
			r.jump("park1")
		elif phase == "park":
			phase = "save"
			r.save("qa-response")
			log("saved")
		else:
			log("end")
			r.quit()
