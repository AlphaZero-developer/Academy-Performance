"""Проверка известных версий и декларации ABI. До успеха игра не перехватывается."""

import ctypes
import hashlib
import os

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
	"""Подключает PyDLL только для работы с объектами CPython под GIL."""
	root = os.path.dirname(os.path.dirname(os.path.abspath(folder)))
	for name, expected in _FILES.items():
		with open(os.path.join(root, name), "rb") as source:
			if hashlib.sha256(source.read()).hexdigest() != expected:
				raise RuntimeError("unsupported game module " + name)
	dll = ctypes.CDLL(os.path.join(folder, "academy_performance.dll"))
	bridge = ctypes.PyDLL(os.path.join(folder, "academy_performance.dll"))
	if dll.ap_layout() != ABI_VERSION:
		raise RuntimeError("incompatible schedule kernel")
	bridge.ap_watched.argtypes = [ctypes.py_object] * 6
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
