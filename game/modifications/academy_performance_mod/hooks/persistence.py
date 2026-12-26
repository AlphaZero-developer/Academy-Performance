"""Подключение обходчиков только к проверенным версиям игры и Ren'Py."""

import sys
from . import known_source

from .. import diagnostics
from . import cache_lookup, history_columns, history_candidates
from . import archive, frozen, history, page_bytes, purge, replace, save_frames, serialization, snapshot

_ROLLBACK = ("70a968d23e7fe461708ce4354e0f4ce713e1f1c5bf5f506f77dc2472d1302353", "0808ee26a7209f7fe53d79374458d8e58fd8c54c7645cc15953faaf73e99b0d5")
_PERSISTENCE = ("9a50294c235c9cdc235d0def5510426291ae36c0da0ec6bd4b6c865379597275", "5ad44c81319f1dac9ad421e062338805c0a648b92bf9dabaa29cc949008b6fac")
_PICKLE = ("12cb2194055dee2e046d57af37537264dd97baf0cad2748fbdbdfa605b698af7", "6e39a5550db0faa13c2f492710abb55b5a1a741dc4a0f10b9922c5225a3b1413")
_OBJECT = ("c61c64345cb558aec392428ec4f4ed69b2b78caa8674216b57928a25759fb20f", "850da0843bb43d79f0394e28635e28810d3512ef8568589a8df78059c3f5e586")
_PRESENTATION = ("2fb1406ad3e49b636f2fcb039c687c5cf4b822fe98205db3a01316a07b8e66c8", "28cc35785b38c8330880fe604171bcab11af82c6166630bb793cc0e53bfa54cd")
_TIME = ("47086e0591f1fca3a4c9e0dddd8231bc8962bfd26c3266ea1193d70b99b9df2f", "857c7e3b7a737eb278a2dbcee2d8c0977a94f8aa0cec440c764cacd236c18a3d")


def _frames(api, cleanup):
	try:
		import academy_time_presentation as presentation
		import academy_time_runtime as runtime

		if _known(presentation, "capture", _PRESENTATION) and _known(runtime, "_can_yield", _TIME):
			save_frames.install_values(api, cleanup, presentation)
			return save_frames.build(api, presentation, runtime)
	except (ImportError, OSError, AttributeError) as error:
		diagnostics.warn(api.write_log, "save presentation", error)
	return None


def _known(module, name, digest, owner=None):
	fn = getattr(module if owner is None else owner, name, None)
	if fn is None or getattr(fn, "__globals__", None) is not vars(module):
		return False
	return known_source(module, digest)


def install(api, cleanup):
	"""Оставляет штатные функции активными при несовместимой версии или чужом перехвате."""
	rollback = sys.modules.get("renpy.rollback")
	saves = sys.modules.get("academy_npc_persistence")
	records = sys.modules.get("academy_npc_records")
	try:
		columns = None
		if _known(rollback, "reached", _ROLLBACK):
			purge.install(api, cleanup, rollback, records)
			objects = sys.modules.get("renpy.object")
			if objects is not None and _known(objects, "__getstate__", _OBJECT, objects.Object):
				columns = rollback.Rollback, objects.Object, history_columns.split
		if hasattr(object, "__getstate__") and _known(saves, "_snapshot_graph", _PERSISTENCE):
			page_bytes.install(api, cleanup, records)
			history.install(
				api, cleanup, saves, records, history_candidates.inspect_fields
			)
			if getattr(api.config, "version", None) == "0.984":
				cache_lookup.install(saves, cleanup)
			walk = snapshot.build(records)
			replace(cleanup, saves, "_snapshot_graph", walk)
			prepare = saves._prepare_save_record
			codec = sys.modules.get("renpy.compat.pickle")
			if records is not None and _known(codec, "dump", _PICKLE):
				background = None
				if columns is not None:
					background = frozen.install(api, cleanup, saves, records)
				prepare = serialization.install(
					api, cleanup, records, codec, prepare, columns, background,
					_frames(api, cleanup) if background else None,
				)
			prepare = diagnostics.measure_ui(api.write_log, "save snapshot", prepare)
			replace(cleanup, saves, "_prepare_save_record", prepare)
			record = saves.FastSaveRecord
			write = record._write_archive
			if getattr(write, "__globals__", None) is vars(saves):
				replace(cleanup, record, "_write_archive", archive.build(api, write))
	except (OSError, AttributeError, TypeError) as error:
		diagnostics.warn(api.write_log, "save hooks", error)
