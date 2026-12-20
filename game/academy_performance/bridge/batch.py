"""Один синхронный вызов для всего списка. В Rayon передаются только числа."""

import ctypes, struct
from collections.abc import Mapping
from ..diagnostics import stats
from ..scratch import _local
from .layout import _ROW, _KEYS
from .resident import prepared
from .compat import pack
from ..pipeline.state import advance
from ..pipeline.decision import decision
from ..pipeline.deadline import next_update


from .places import _open_set


class Batch:
	"""Данные одного тика. Строки связаны с объектами лишь до закрытия генератора."""

	pack = pack
	prepared = prepared
	advance = advance
	decision = decision
	next_update = next_update

	def __init__(self, s, dll, roster, now):
		self.ar = ar = s.academy_npc_routines
		self.now = now
		self.rows = {}
		self.day = now // 1440
		self.store = s
		runtime = s.academy_distribution_runtime
		self.since = runtime._continuous_since
		self.precise = (
			self.since is not None
			and runtime._last_now is not None
			and now - runtime._last_now <= 1
		)
		self.rooms = {
			k: "school_class" + str(i)
			for i in range(1, 4)
			for k in (i, str(i), "school_class" + str(i))
		}

		data = getattr(_local, "data", None)
		if data is None or len(data) < len(roster) * _ROW.size:
			data = _local.data = bytearray(len(roster) * _ROW.size)
		opened = _open_set(s, ar, now)
		protected = s._rnpc_routine_protected()
		schedules = getattr(s, "what_are_doing", {})
		living = getattr(s, "RNPC_for_cohabitation", None)
		partner = (
			s.rnpc_roster_actor_key(living.get("id"))
			if isinstance(living, Mapping) and living.get("state") is True
			else None
		)
		self.campuses = {}
		self.masks = {}
		scheduled = schedules.get if schedules and isinstance(schedules, Mapping) else None
		records = []
		buf = memoryview(data).cast("d")
		prepare = getattr(dll, "prepare", None)
		self._collect(roster, scheduled, prepare, buf, data, opened, protected, partner, records)
		n = len(self.rows)
		if not n:
			return
		self.out = getattr(_local, "out", None)
		_local.out = None
		if self.out is None or len(self.out) < 44 * n:
			self.out = (ctypes.c_double * (44 * n))()
		if prepare and prepare(
			records, _KEYS, opened, ctypes.addressof(ctypes.c_char.from_buffer(data)), n
		):
			raise RuntimeError("invalid native input")
		if dll.ap_batch_v1(ctypes.addressof(ctypes.c_char.from_buffer(data)), self.out, n, now):
			raise RuntimeError("native batch rejected")
		stats["batches"] += 1
		stats["rows"] += n

	def _collect(self, roster, scheduled, prepare, buf, data, opened, protected, partner, records):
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
					record = self.prepared(buf, actor, npc, opened, protected, partner)
					if record:
						records.append(record)
						continue
				prev = len(self.rows)
				self.pack(data, actor, npc, opened, protected, partner)
				if len(self.rows) > prev:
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
