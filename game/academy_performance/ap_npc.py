"""Установка Academy Performance для Academy Life 0.983 Win64."""

import os, functools

__path__ = [os.path.dirname(__file__)]
__package__ = __name__
from .bridge.batch import Batch
from .diagnostics import stats
from .hooks import locations, mixed, social, watch
from .scratch import _local
from .pipeline.ordered import _ordered

from .bridge.library import open_library


def install(s, folder, threads=None, log=print):
	"""Устанавливает перехват только после проверки DLL и версии сценариев."""
	original = s._rnpc_routine_tick_changed_steps
	if getattr(original, "_ap_installed", False):
		return True
	ar = s.academy_npc_routines
	try:
		if os.environ.get("ACADEMY_NPC_DISABLE") == "1":
			return False
		dll, watched = open_library(folder)
		count = dll.ap_init(int(threads or os.environ.get("ACADEMY_NPC_THREADS", "12")))
		if not count:
			raise RuntimeError("thread pool unavailable")
		stats["threads"] = count
	except Exception as exc:
		log("Academy Performance: using Python: " + str(exc))
		return False

	runtime = s.academy_distribution_runtime
	watch.install(runtime, watched)
	locations.install(runtime)
	social.install(s, runtime)
	mixed.install(s)
	baseline = ar.advance, ar.decision, ar.next_update

	@functools.wraps(original)
	def steps(roster, now, full_roster):
		if (
			len(roster) < 2
			or (ar.advance, ar.decision, ar.next_update) != baseline
			or getattr(_local, "active", None) is not None
		):
			return (yield from original(roster, now, full_roster))
		try:
			batch = Batch(s, dll, roster, now)
		except Exception as exc:
			stats["errors"] += 1
			if stats["errors"] == 1:
				log("Academy Performance: batch fallback: " + repr(exc))
			return (yield from original(roster, now, full_roster))
		if not batch.rows:
			return (yield from original(roster, now, full_roster))
		if (
			full_roster
			and len(batch.rows) == len(roster) == len(runtime._actors)
			and all(
				batch.out[row[0] + 43] == 1
				and type(row[6]) is dict
				and row[6].get("legacy_home_checked")
				and "legacy_home_until" not in row[6]
				for row in batch.rows.values()
			)
		):
			stats["ordered"] += 1
			it = _ordered(batch, roster, now)
		else:
			it = original(roster, now, full_roster)
		return (yield from _resume(it, batch))

	steps._ap_installed = True
	s._rnpc_routine_tick_changed_steps = steps
	log("Academy Performance: active, Rayon threads=" + str(count))
	return True


def _resume(it, batch):
	# В паузе не оставляем доступ к незавершённому пакету для другого тика.
	try:
		while True:
			_local.active = batch
			try:
				item = next(it)
			except StopIteration as stop:
				return stop.value
			finally:
				_local.active = None
			yield item
	finally:
		it.close()
		_local.out = batch.out
