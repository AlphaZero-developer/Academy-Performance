"""Один синхронный вызов для всего списка. В Rayon передаются только числа."""

import ctypes
import struct
from collections.abc import Mapping

from ..diagnostics import stats
from ..pipeline.deadline import next_update
from ..pipeline.decision import decision
from ..pipeline.state import advance
from ..rules import DAY
from ..scratch import _local
from .compat import pack
from .layout import _KEYS, _ROW, Response
from .places import _open_set
from .resident import prepared


class Batch:
	"""Данные одного тика. Строки связаны с объектами лишь до закрытия генератора."""

	pack = pack
	prepared = prepared
	advance = advance
	decision = decision
	next_update = next_update

	def __init__(self, store, dll, roster, now):
		self.ar = ar = store.academy_npc_routines
		self.now = now
		self.rows = {}
		self.day = now // DAY
		self.store = store
		runtime = store.academy_distribution_runtime
		self.since = runtime._continuous_since
		self.precise = (
			self.since is not None
			and runtime._last_now is not None
			and now - runtime._last_now <= 1
		)
		self.rooms = {
			alias: "school_class" + str(number)
			for number in range(1, 4)
			for alias in (number, str(number), "school_class" + str(number))
		}

		data = getattr(_local, "data", None)
		if data is None or len(data) < len(roster) * _ROW.size:
			data = _local.data = bytearray(len(roster) * _ROW.size)
		opened = _open_set(store, ar, now)
		protected = store._rnpc_routine_protected()
		schedules = getattr(store, "what_are_doing", {})
		living = getattr(store, "RNPC_for_cohabitation", None)
		partner = (
			store.rnpc_roster_actor_key(living.get("id"))
			if isinstance(living, Mapping) and living.get("state") is True
			else None
		)
		self.campuses = {}
		self.masks = {}
		scheduled = schedules.get if schedules and isinstance(schedules, Mapping) else None
		records = []
		buffer = memoryview(data).cast("d")
		prepare = getattr(dll, "prepare", None)
		self._collect(roster, scheduled, prepare, buffer, data, opened, protected, partner, records)
		row_count = len(self.rows)
		if not row_count:
			return
		self.out = getattr(_local, "out", None)
		# Вложенный тик не должен перезаписать результаты приостановленного генератора.
		_local.out = None
		if self.out is None or len(self.out) < Response.WIDTH * row_count:
			self.out = (ctypes.c_double * (Response.WIDTH * row_count))()
		if prepare and prepare(
			records, _KEYS, opened, ctypes.addressof(ctypes.c_char.from_buffer(data)), row_count
		):
			raise RuntimeError("invalid native input")
		if dll.ap_batch_v1(
			ctypes.addressof(ctypes.c_char.from_buffer(data)), self.out, row_count, now
		):
			raise RuntimeError("native batch rejected")
		stats["batches"] += 1
		stats["rows"] += row_count

	def _collect(
		self, roster, scheduled, prepare, buffer, data, opened, protected, partner, records
	):
		for actor, npc in roster:
			if (
				not isinstance(actor, str)
				or not actor.startswith("npc")
				or not actor[3:].isdecimal()
			):
				continue
			if id(npc) in self.rows:
				raise ValueError("duplicate npc")
			if scheduled and scheduled(actor):
				continue
			try:
				if prepare:
					record = self.prepared(buffer, actor, npc, opened, protected, partner)
					if record:
						records.append(record)
						continue
				previous_count = len(self.rows)
				self.pack(data, actor, npc, opened, protected, partner)
				if len(self.rows) > previous_count:
					records.append(None)
			except (
				TypeError,
				ValueError,
				KeyError,
				AttributeError,
				IndexError,
				OverflowError,
				struct.error,
			):
				stats["unsupported"] += 1
