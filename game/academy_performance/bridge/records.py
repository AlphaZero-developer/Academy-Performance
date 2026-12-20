"""Упакованные записи читаются только через штатные методы."""

import sys


def _reader(npc):

	records = sys.modules.get("academy_npc_records")
	if (
		records
		and type(npc).get is getattr(records, "_get", None)
		and records._originals.get("get") is dict.get
		and records._page(npc) is None
	):
		return dict.get.__get__(npc)
	return npc.get
