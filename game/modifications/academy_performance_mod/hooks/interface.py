"""Проверка точек интеграции с интерфейсом Academy Life 0.983."""

import hashlib
import sys
from pathlib import Path

from .. import diagnostics
from . import assets, attributes, dialogue, motion, replace, sleep, sprites

_ATL = "9e777e953bf06c60ae428be3309f502bc4773544c1aa9bc8e5666168535795a2"
_UI = "af70323ee0eb5b40c6b3cb69b75047d5a90c5d5857132396e3e972e685605dc5"
_LOADER = "d4c03d4fa59849bcef2e49fd60cf72361a3783f976c5a0c0a867a3404a385b6d"
_LOADING = "dc8eec6ee26649daa9fe2ea1a77443c68bbe822acae50385e13cdf2e2efcdf21"

_LISTS = "b1c89f3c675f594b13a318ef73ac47544d64b59c83bf99b622e9540fbf9e594b"
_CROPS = "42d1ff10227642ec07262652a01cb3b5ff77a3c4e020d289217310a03d3c7230"
_EFFECTS = "5b29197fb43779dc677b7c5c958f0a155002c09775e8a04a70d0cb22b1dae553"


def _known(module, digest, api):
	if module is None:
		return False
	try:
		return hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest() == digest
	except (OSError, TypeError, AttributeError) as exc:
		diagnostics.warn(api.write_log, "UI module", exc)
		return False


def install(api, cleanup):
	"""Проверяет модули независимо. При обновлении одного остальные остаются доступны."""
	atl = sys.modules.get("renpy.atl")
	runtime = sys.modules.get("academy_ui_runtime")
	if _known(runtime, _UI, api):
		sleep.install(api, cleanup, runtime)
		if _known(atl, _ATL, api):
			motion.install(api, cleanup, atl, runtime)

	loading = sys.modules.get("academy_npc_loading")
	loader = sys.modules.get("renpy.loader")
	known_loading = _known(loading, _LOADING, api) and _known(loader, _LOADER, api)
	if known_loading:
		assets.install(api, cleanup, loading, loader)

	lists = sys.modules.get("academy_ui_lists")
	if _known(lists, _LISTS, api) and getattr(lists.mc_stats_key, "__globals__", None) is vars(lists):
		key = diagnostics.measure_ui(api.write_log, "UI attributes", attributes.build(lists))
		replace(cleanup, lists, "mc_stats_key", key)

	crops = sys.modules.get("academy_sprite_crops")
	effects = sys.modules.get("academy_sprite_effects")
	if not _known(crops, _CROPS, api) or not _known(effects, _EFFECTS, api):
		return
	if not sprites.install(api, cleanup, crops, effects):
		return
	if known_loading:
		dialogue.install(api, cleanup, loading, effects)
	predict = api.display.predict
	hook = diagnostics.measure_ui(api.write_log, "UI prediction", predict.displayable)
	if hook is not predict.displayable:
		replace(cleanup, predict, "displayable", hook)
