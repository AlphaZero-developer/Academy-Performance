"""Упакованные записи читаются только через штатные методы."""

import sys


def _reader(npc):
	records = sys.modules.get("academy_npc_records")
	if (
		records
		and type(npc).get in (getattr(records, "_get", None), _plain_get)
		and records._originals.get("get") is dict.get
		and records._page(npc) is None
	):
		return dict.get.__get__(npc)
	return npc.get


def _plain_get(value, key, default=None):
	if id(value) not in _records._pages:
		return dict.get(value, key, default)
	return _records._get(value, key, default)


def install(mapping, cleanup):
	global _records
	from ..hooks import known_source, replace
	records = sys.modules.get("academy_npc_records")
	if (records and mapping.get is getattr(records, "_get", None)
			and records._originals.get("get") is dict.get
			and known_source(records, {"23fcbd18c86151625384b34a408c6587077b397d2e32858209229049fe76d7d2"})):
		_records = records
		replace(cleanup, mapping, "get", _plain_get)
