"""Перехватчики не должны устанавливаться при ошибке загрузки или несовместимом ABI."""

import ctypes
import os
import sys
from pathlib import Path

sys.argv[1:] = ["12", "0", "fixture"]
fixture = Path(__file__).with_name("tick.py")
exec(compile(fixture.read_text(encoding="utf-8"), str(fixture), "exec"))

from ap_npc import diagnostics
from ap_npc.live import Switch


def operations():
	return (
		rt._bind,
		rt._sync_locations,
		store._rnpc_routine_tick_changed_steps,
		store.rnpc_routine_context,
		store.rnpc_routine_deadline,
		store._rnpc_routine_advance,
		store._rnpc_routine_plan,
	)


def missing(*args):
	raise FileNotFoundError("test missing DLL")


def incompatible(*args):
	return NS(ap_layout=lambda: -1)


def fail_attachment(runtime):
	raise RuntimeError("test attachment")


original = ctypes.CDLL
before = operations()
try:
	for load in (missing, incompatible):
		ctypes.CDLL = load
		assert not ap.install(store, folder)
		assert operations() == before
		reset()
		tick(60)
		assert not rt._suspend and not ap.stats
finally:
	ctypes.CDLL = original

loads = []


def track_dll(event, args):
	if event == "ctypes.dlopen" and str(args[0]).lower().endswith("academy_performance.dll"):
		loads.append(args[0])


sys.addaudithook(track_dll)
messages = []
switch = Switch(store, folder, messages.append, threads=2)
build = ap.locations.build
interval = diagnostics._interval
try:
	ap.locations.build = fail_attachment
	for _ in range(3):
		assert not switch.apply(True)
		assert operations() == before
		assert not switch.active
	assert len(messages) == 1 and "test attachment" in messages[0]
	diagnostics._interval = 0
	diagnostics.flush_due(messages.append)
	diagnostics.flush_due(messages.append)
	assert len(messages) == 2 and "repeats=2" in messages[1]
finally:
	ap.locations.build = build
	diagnostics._interval = interval


def broken_log(message):
	raise OSError("test log")


switch.log = broken_log
assert switch.apply(True)
bind = rt._bind
assert bind is not before[0]
assert switch.apply(True) and rt._bind is bind
assert not switch.apply(False) and operations() == before
assert not switch.apply(False) and operations() == before
print("PASS partial setup rollback, repeated error summary and log failure")

assert ap.install(store, folder, 2)
installed = operations()
assert ap.install(store, folder, 2) and installed == operations()
assert ap.open_library(folder) is ap.open_library(Path(folder) / "bridge" / "..")
assert loads == [os.path.join(folder, "academy_performance.dll")], loads
print("PASS missing DLL, bad ABI, original tick, repeated install and single DLL load")
