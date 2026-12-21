"""Проверка известных версий и декларации ABI. До успеха игра не перехватывается."""

import ctypes
import functools
import hashlib
import os
import sys
from pathlib import Path

from .layout import ABI_VERSION

_FILES = {
	"game/python-packages/academy_npc_routines.py": (
		"94b3e3ec5c2edd0fb1185527fecff65014eac14bc3afdd96a8a22c5b7ee8d075"
	),
	"game/python-packages/academy_distribution_runtime.py": (
		"24353904fbb4916a9263e547182c3a3839a34e9c933e755695427b4be6c725d9"
	),
	"game/python-packages/academy_npc_records.py": (
		"4ff5ffce819c1d3668facf5b3bb76f82aad5b747e8bad828a2b2a6118d483f2b"
	),
	"renpy/revertable.py": ("aaf21f22649db2d999fcba865a62f4950eb1a8a16e6b7d03b0cf3af49738e426"),
}


def open_library(folder):
	"""Один дескриптор для числового расчёта и для работы под GIL."""
	return _open_library(Path(folder).resolve())


@functools.cache
def _open_library(folder):
	if (
		sys.implementation.name != "cpython"
		or sys.version_info[:2] != (3, 12)
		or ctypes.sizeof(ctypes.c_void_p) != 8
		or object.__basicsize__ != 16
		or tuple.__basicsize__ != 24
		or tuple.__itemsize__ != 8
		or list.__basicsize__ != 40
		or list.__itemsize__ != 0
		or hasattr(sys, "getobjects")
	):
		raise RuntimeError("unsupported CPython object layout")
	# <корень>/game/modifications/academy_performance_mod
	root = folder.parents[2]
	for name, expected in _FILES.items():
		with (root / name).open("rb") as source:
			if hashlib.sha256(source.read()).hexdigest() != expected:
				raise RuntimeError("unsupported game module " + name)
	path = os.fspath(folder / "academy_performance.dll")
	dll = ctypes.CDLL(path)
	if dll.ap_layout() != ABI_VERSION:
		raise RuntimeError("incompatible schedule kernel")
	bridge = ctypes.PyDLL(path, handle=dll._handle)
	bridge.ap_watched.argtypes = [ctypes.py_object] * 6
	dll.history_fields = bridge.ap_history_fields
	dll.history_fields.argtypes = [ctypes.py_object] * 3
	dll.history_fields.restype = ctypes.c_int
	dll.history_string_keys = bridge.ap_history_string_keys
	dll.history_string_keys.argtypes = [ctypes.py_object] * 2
	dll.history_string_keys.restype = ctypes.c_int
	dll.history_columns = bridge.ap_history_columns
	dll.history_columns.argtypes = [ctypes.py_object] * 5
	dll.history_columns.restype = ctypes.c_int
	dll.history_freeze = bridge.ap_history_freeze
	dll.history_freeze.argtypes = [ctypes.py_object] * 5
	dll.history_freeze.restype = ctypes.c_int
	dll.history_children = bridge.ap_history_children
	dll.history_children.argtypes = [ctypes.py_object] * 3
	dll.history_children.restype = ctypes.c_int
	dll.history_scan = bridge.ap_history_scan
	dll.history_scan.argtypes = [ctypes.py_object] * 5
	dll.history_scan.restype = ctypes.c_int
	dll.history_reach = bridge.ap_history_reach
	dll.history_reach.argtypes = [ctypes.py_object] * 4
	dll.history_reach.restype = ctypes.c_int
	dll.prepare = bridge.ap_pack_v3
	dll.prepare.argtypes = [ctypes.py_object] * 3 + [ctypes.c_void_p, ctypes.c_size_t]
	dll.ap_init.argtypes = [ctypes.c_size_t]
	dll.ap_init.restype = ctypes.c_size_t
	dll.ap_batch_v1.argtypes = [
		ctypes.c_void_p,
		ctypes.c_void_p,
		ctypes.c_size_t,
		ctypes.c_int64,
	]
	dll.ap_batch_v1.restype = ctypes.c_int
	return dll, bridge.ap_watched
