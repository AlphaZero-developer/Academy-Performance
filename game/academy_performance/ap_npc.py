"""Установка Academy Performance для Academy Life 0.983 Win64."""

import functools
import os

__path__ = [os.path.dirname(__file__)]
__package__ = __name__
from .bridge.batch import Batch
from .bridge.layout import Response, Row
from .bridge.library import open_library
from .diagnostics import stats
from .hooks import locations, mixed, social, watch
from .pipeline.ordered import _ordered
from .scratch import _local


def install(s, folder, threads=None, log=print):
	"""Устанавливает перехват только после проверки DLL и версии сценариев."""
	store = s
	original = store._rnpc_routine_tick_changed_steps
	if getattr(original, "_ap_installed", False):
		return True
	ar = store.academy_npc_routines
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

	runtime = store.academy_distribution_runtime
	watch.install(runtime, watched)
	locations.install(runtime)
	social.install(store, runtime)
	mixed.install(store)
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
			batch = Batch(store, dll, roster, now)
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
				batch.out[row[Row.OFFSET] + Response.VALID] == 1
				and type(row[Row.PREVIOUS]) is dict
				and row[Row.PREVIOUS].get("legacy_home_checked")
				and "legacy_home_until" not in row[Row.PREVIOUS]
				for row in batch.rows.values()
			)
		):
			stats["ordered"] += 1
			steps_iter = _ordered(batch, roster, now)
		else:
			steps_iter = original(roster, now, full_roster)
		return (yield from _resume(steps_iter, batch))

	steps._ap_installed = True
	store._rnpc_routine_tick_changed_steps = steps
	log("Academy Performance: active, Rayon threads=" + str(count))
	return True


def _resume(steps_iter, batch):
	# В паузе не оставляем доступ к незавершённому пакету для другого тика.
	try:
		while True:
			_local.active = batch
			try:
				item = next(steps_iter)
			except StopIteration as stop:
				return stop.value
			finally:
				_local.active = None
			yield item
	finally:
		steps_iter.close()
		_local.out = batch.out
