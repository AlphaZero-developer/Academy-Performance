"""Подключение обходчиков только к проверенным версиям игры и Ren'Py."""

import hashlib
import sys
from pathlib import Path

from .. import diagnostics
from . import archive, history, page_bytes, purge, replace, snapshot

_ROLLBACK = "0808ee26a7209f7fe53d79374458d8e58fd8c54c7645cc15953faaf73e99b0d5"
_PERSISTENCE = "5ad44c81319f1dac9ad421e062338805c0a648b92bf9dabaa29cc949008b6fac"


def _known(module, name, digest):
	fn = getattr(module, name, None)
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
		if _known(rollback, "reached", _ROLLBACK):
			purge.install(api, cleanup, rollback, records, dll.history_reach)
		if _known(saves, "_snapshot_graph", _PERSISTENCE):
			page_bytes.install(api, cleanup, records)
			history.install(api, cleanup, saves, records)
			walk = snapshot.build(records, dll.history_children, dll.history_scan)
			replace(cleanup, saves, "_snapshot_graph", walk)
			prepare = diagnostics.measure_ui(
				api.write_log, "save snapshot", saves._prepare_save_record
			)
			replace(cleanup, saves, "_prepare_save_record", prepare)
			record = saves.FastSaveRecord
			write = record._write_archive
			if getattr(write, "__globals__", None) is vars(saves):
				replace(cleanup, record, "_write_archive", archive.build(api, write))
	except (OSError, AttributeError, TypeError) as error:
		diagnostics.warn(api.write_log, "save hooks", error)
