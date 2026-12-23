"""Подключение обходчиков только к проверенным версиям игры и Ren'Py."""

import hashlib
import sys
from pathlib import Path

from .. import diagnostics
from . import archive, frozen, history, page_bytes, purge, replace, save_frames, serialization, snapshot

_ROLLBACK = "0808ee26a7209f7fe53d79374458d8e58fd8c54c7645cc15953faaf73e99b0d5"
_PERSISTENCE = "5ad44c81319f1dac9ad421e062338805c0a648b92bf9dabaa29cc949008b6fac"
_PICKLE = "6e39a5550db0faa13c2f492710abb55b5a1a741dc4a0f10b9922c5225a3b1413"
_OBJECT = "850da0843bb43d79f0394e28635e28810d3512ef8568589a8df78059c3f5e586"
_PRESENTATION = "28cc35785b38c8330880fe604171bcab11af82c6166630bb793cc0e53bfa54cd"
_TIME = "857c7e3b7a737eb278a2dbcee2d8c0977a94f8aa0cec440c764cacd236c18a3d"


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
	return (
		hashlib.sha256(Path(module.__file__).with_suffix(".py").read_bytes()).hexdigest() == digest
	)


def install(api, cleanup, dll):
	"""Оставляет штатные функции активными при несовместимой версии или чужом перехвате."""
	rollback = sys.modules.get("renpy.rollback")
	saves = sys.modules.get("academy_npc_persistence")
	records = sys.modules.get("academy_npc_records")
	try:
		columns = None
		if _known(rollback, "reached", _ROLLBACK):
			purge.install(api, cleanup, rollback, records, dll.history_reach)
			objects = sys.modules.get("renpy.object")
			if objects is not None and _known(objects, "__getstate__", _OBJECT, objects.Object):
				columns = rollback.Rollback, objects.Object, dll.history_columns
		if _known(saves, "_snapshot_graph", _PERSISTENCE):
			page_bytes.install(api, cleanup, records)
			history.install(
				api, cleanup, saves, records, dll.history_fields, dll.history_string_keys
			)
			walk = snapshot.build(records, dll.history_children, dll.history_scan)
			replace(cleanup, saves, "_snapshot_graph", walk)
			prepare = saves._prepare_save_record
			codec = sys.modules.get("renpy.compat.pickle")
			if records is not None and _known(codec, "dump", _PICKLE):
				background = None
				if columns is not None:
					background = frozen.install(api, cleanup, saves, dll.history_freeze, records)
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
