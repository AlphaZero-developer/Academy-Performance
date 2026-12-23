"""Установка Academy Performance для Academy Life 0.983 Win64."""

import functools
import os

__path__ = [os.path.dirname(__file__)]
__package__ = __name__
from .bridge.batch import Batch
from .bridge.layout import Response, Row
from .bridge.library import open_library
from . import diagnostics
from .diagnostics import stats
from .hooks import choice, generation, persistence
from .hooks import events, interface, locations, mixed, replace, social, watch, window
from .pipeline.ordered import _ordered
from .scratch import _local


def install(store, folder, threads=None, log=print):
	"""Запускает расчёт вне менеджера на стенде. При отказе не меняет функции игры."""
	from .live import Switch

	if getattr(store._rnpc_routine_tick_changed_steps, "_ap_installed", False):
		return True
	if os.environ.get("ACADEMY_NPC_DISABLE") == "1":
		return False
	switch = Switch(store, folder, log, threads=threads)
	if not switch.apply(True):
		return False
	switch.register()
	return True


def attach(store, folder, api, cleanup):
	"""Подключает индексы и интерфейс до закрытия ExitStack. Ошибки передаёт вызывающему."""
	runtime = store.academy_distribution_runtime
	dll, watched = open_library(folder)
	replace(cleanup, runtime, "_bind", watch.build(runtime, watched))
	replace(cleanup, runtime, "_sync_locations", locations.build(runtime))
	if api is not None:
		watch.install_roster(runtime, cleanup, api.write_log)
		window.install(api, cleanup)
		interface.install(api, cleanup)
		choice.install(api, cleanup)
		generation.install(store, api, cleanup)
		persistence.install(api, cleanup, dll)


def prepare(store, hooks, folder, threads, log, api):
	"""Заполняет копию таблицы функций. Ошибки ABI и запуска пула прерывают подготовку."""
	original = hooks._rnpc_routine_tick_changed_steps
	ar = store.academy_npc_routines
	dll, _ = open_library(folder)
	count = dll.ap_init(int(threads or os.environ.get("ACADEMY_NPC_THREADS", "12")))
	if not count:
		raise RuntimeError("thread pool unavailable")
	stats["threads"] = count
	runtime = store.academy_distribution_runtime
	social.install(store, runtime, hooks)
	mixed.install(store, hooks)
	if api is not None:
		events.install(store, api, hooks)
	baseline = ar.advance, ar.decision, ar.next_update
	prepare_batch = diagnostics.measure_ui(log, "schedule batch", Batch, counter="rows")

	@functools.wraps(original)
	def steps(roster, now, full_roster):
		if (
			len(roster) < 2
			or (ar.advance, ar.decision, ar.next_update) != baseline
			or getattr(_local, "active", None) is not None
		):
			return (yield from original(roster, now, full_roster))
		try:
			batch = prepare_batch(store, dll, roster, now)
		except Exception:
			stats["errors"] += 1
			return (yield from original(roster, now, full_roster))
		if not batch.rows:
			return (yield from original(roster, now, full_roster))
		diagnostics.flush_due(log)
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

	hooks._rnpc_routine_tick_changed_steps = steps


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
