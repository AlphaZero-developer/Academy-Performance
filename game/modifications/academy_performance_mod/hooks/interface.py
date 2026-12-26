"""Проверка точек интеграции с интерфейсом Academy Life 0.984."""

import sys
from . import known_source

from .. import diagnostics
from . import assets, attributes, dialogue, motion, replace, sleep, software, sprites

_ATL = ("ee8a006eaabe47ca20f814eec15dd1b635e693b654cd95d14924d54d53de668b", "9e777e953bf06c60ae428be3309f502bc4773544c1aa9bc8e5666168535795a2")
_UI = ("ad0bac322e1cb2c103b61fb19fea99d18d359bd90b04665186b7d03e5772937a", "af70323ee0eb5b40c6b3cb69b75047d5a90c5d5857132396e3e972e685605dc5")
_LOADER = ("b4f7e44f56084d0a1bb60cd492f3aca8f8c4a9030b1678a714b058a04e07e01d", "d4c03d4fa59849bcef2e49fd60cf72361a3783f976c5a0c0a867a3404a385b6d")
_LOADING = ("dc8eec6ee26649daa9fe2ea1a77443c68bbe822acae50385e13cdf2e2efcdf21",)

_LISTS = ("2b5c1a1d1f076932ef914ebf5eef6023cba7c99797c7c4c7c0bafeafc7d39cd2", "b1c89f3c675f594b13a318ef73ac47544d64b59c83bf99b622e9540fbf9e594b")
_CROPS = ("175ee9a5524bcae37eb14fba02590627f170d8c37ea0da734626578116d4b37d", "42d1ff10227642ec07262652a01cb3b5ff77a3c4e020d289217310a03d3c7230")
_THUMBNAILS = ("adbf32d132ee856c342c8fcb6d2c02be83a1537c5dd9bf8441cdc5a1a69c58fe",)
_EFFECTS = ("6ed18e5054b64a0ff648c1cc62526e9a30b4aa7919d8bdebc5ac7c336426ae14", "5b29197fb43779dc677b7c5c958f0a155002c09775e8a04a70d0cb22b1dae553")
_MODULE = ("4d67a7e0e0f683f0c7000d6f174dd721f2c3e866c255727840146851f67789ef", "c45cc0569c6746564e4b44e0db674bfffe1fc8355c4dbef13cb9e4d4d77be9c0")
_PGRENDER = ("e35adfdf4a9be3bd888078b34ad333f96c50454bdcd58573d8e2f9d7dd4febd4", "9f30e795e2a27328aecf791b73a73db2862313ecb38e3478c11096b46e290d5e")
_IMAGELIKE = ("d5639983df1cb5e83e21af32a81fdee217a9588c2c8d792e59a0a45ec5d8d679", "dbed7622335e19443c5950c594a4d908b3fdfbbf3c982dde0f72429ef86cf521")
_IM = ("f3c067f40a555101e548b57ef2f1049ae33d22960c91299b2532c7f3068aa3c2", "91d79ff60b78394b121095da40e1078356aaec396f21bdac912bcf1b1e678f00")


def _known(module, digest, api):
	return known_source(module, digest)


def install(api, cleanup):
	"""Проверяет модули независимо. При обновлении одного остальные остаются доступны."""
	module = sys.modules.get("renpy.display.module")
	pgrender = sys.modules.get("renpy.display.pgrender")
	if _known(module, _MODULE, api) and _known(pgrender, _PGRENDER, api):
		software.install(api, cleanup, module, pgrender)
		images = sys.modules.get("renpy.display.imagelike")
		if _known(images, _IMAGELIKE, api):
			software.install_frames(api, cleanup, images)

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
		thumbnails = sys.modules.get("academy_sprite_thumbnails")
		if not _known(thumbnails, _THUMBNAILS, api):
			thumbnails = None
		im = api.display.im
		cache = None
		if _known(im, _IM, api) and getattr(im.Cache.tick, "__globals__", None) is vars(im):
			cache = im.Cache
		dialogue.install(api, cleanup, loading, effects, crops, thumbnails, cache)
	predict = api.display.predict
	hook = diagnostics.measure_ui(api.write_log, "UI prediction", predict.displayable)
	if hook is not predict.displayable:
		replace(cleanup, predict, "displayable", hook)
