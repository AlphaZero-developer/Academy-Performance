"""Установка Academy Performance для Academy Life 0.983 и 0.984."""

import functools
import os
import time

if not __package__:
	__path__ = [os.path.dirname(__file__)]
	__package__ = __name__
from . import diagnostics
from .diagnostics import stats
from .hooks import choice, generation, persistence
from .hooks import events, interface, locations, replace, schedule, watch, window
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
	mapping = api.revertable.RevertableDict if api is not None else getattr(store, "dict", dict)
	schedule.install(store.academy_npc_routines, cleanup, mapping)
	_local.pool = None
	if api is not None and api.config.version == "0.984":
		from .parallel import create
		from .bridge import records
		records.install(mapping, cleanup)
		from .hooks import routine
		_local.pool = create(api, folder, store.academy_npc_routines)
		if _local.pool:
			routine.accelerate(store, cleanup)
			cleanup.callback(_local.pool.close)
			cleanup.callback(setattr, _local, "pool", None)
	replace(cleanup, runtime, "_bind", watch.build(runtime))
	replace(cleanup, runtime, "_sync_locations", locations.build(runtime))
	if api is not None:
		watch.install_roster(runtime, cleanup, api.write_log)
		window.install(api, cleanup)
		interface.install(api, cleanup)
		if api.config.version == "0.983":
			from .hooks import choice983
			choice983.install(api, cleanup)
		else:
			choice.install(api, cleanup)
		generation.install(store, api, cleanup)
		persistence.install(api, cleanup)


def prepare(store, hooks, folder, threads, log, api):
	original = hooks._rnpc_routine_tick_changed_steps
	if api is not None:
		if api.config.version == "0.983":
			from .hooks import social, events983
			events983.install(store, api, hooks)
			social.install(store, store.academy_distribution_runtime, hooks)
		else:
			from .hooks import routine
			routine.install(store, hooks)
			events.install(store, api, hooks)

	@functools.wraps(original)
	def steps(roster, now, full_roster):
		if len(roster) < 2 or getattr(_local, "active", False):
			return (yield from original(roster, now, full_roster))
		stats["batches"] += 1
		stats["rows"] += len(roster)
		diagnostics.flush_due(log)
		pool = getattr(_local, "pool", None) if len(roster) >= 256 else None
		ready = None
		if pool and pool.eligible(now):
			from .batch import Batch
			ready = Batch(pool, roster, now)
		return (yield from _resume(original(roster, now, full_roster), pool, ready))

	hooks._rnpc_routine_tick_changed_steps = steps


def _resume(steps_iter, pool=None, ready=None):
	elapsed = 0.0
	try:
		while True:
			_local.active = True
			_local.batch = ready
			if pool:
				start = time.perf_counter()
			try:
				item = next(steps_iter)
			except StopIteration as stop:
				return stop.value
			finally:
				_local.active = False
				_local.batch = None
				if pool:
					elapsed += time.perf_counter() - start
			yield item
	finally:
		steps_iter.close()
		if pool:
			pool.elapsed = elapsed
