"""Перехватчики не должны устанавливаться при ошибке загрузки или несовместимом ABI."""

import ctypes
import sys
from pathlib import Path

sys.argv[1:] = ["12", "0", "fixture"]
fixture = Path(__file__).with_name("tick.py")
exec(compile(fixture.read_text(encoding="utf-8"), str(fixture), "exec"))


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

assert ap.install(store, folder, 2)
installed = operations()
assert ap.install(store, folder, 2) and installed == operations()
print("PASS missing DLL, bad ABI, original tick and repeated install")
