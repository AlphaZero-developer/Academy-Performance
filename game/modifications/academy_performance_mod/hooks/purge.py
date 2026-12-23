"""Временная таблица достижимости только для штатной очистки журнала."""

import functools
from contextvars import ContextVar

from .. import diagnostics
from . import reachability, replace, save_frames


def _supported(log, entry_type, method):
	# Неизвестные записи и подменённые методы могут читать таблицу целиком.
	# Проверяем даже очищенные записи, поскольку новая очистка меняет флаги.
	for entry in reversed(log.log):
		if (
			type(entry) is not entry_type
			or getattr(entry.purge_unreachable, "__func__", None) is not method
		):
			return False
		if entry.purged:
			break
		for obj, _ in entry.objects:
			if type(obj) is tuple or type(obj) in reachability._SCALARS:
				return False
	return True


def install(api, cleanup, rollback, records, reach=None):
	"""Ограничивает сокращённый обход частной таблицей одного вызова движка."""
	full = reachability.build(rollback, records)
	compact = reachability.build(rollback, records, pruning=True, reach=reach)
	log_type = rollback.RollbackLog
	entry_type = rollback.Rollback
	purge = log_type.purge_unreachable
	entry_purge = entry_type.purge_unreachable
	roots = rollback.reached_vars
	for method in (purge, entry_purge, roots):
		if getattr(method, "__globals__", None) is not vars(rollback):
			return

	active = ContextVar("academy_purge", default=None)

	@functools.wraps(roots)
	def start(store, reachable, wait):
		scope = active.get()
		if scope and scope[0] is store and scope[1] is None and wait is None:
			scope[1] = reachable
		return roots(store, reachable, wait)

	def dispatch(obj, reachable, wait):
		scope = active.get()
		if scope and reachable is scope[1] and wait is None:
			# В журнале тысячи пустых списков пар. Сам список может быть
			# целью следующей записи отката, но дочерних ссылок у него нет.
			if type(obj) is list and not obj:
				reachable.setdefault(id(obj), obj)
				if len(reachable) % 128 == 0:
					save_frames.checkpoint()
				return
			save_frames.checkpoint()
			return compact(obj, reachable, wait)
		return full(obj, reachable, wait)

	@functools.wraps(purge)
	def run(self, roots, wait=None):
		if (
			wait is not None
			or type(self) is not log_type
			or not _supported(self, entry_type, entry_purge)
		):
			return purge(self, roots, wait)

		save_frames.checkpoint()
		scope = [roots, None]
		token = active.set(scope)
		try:
			return purge(self, roots, wait)
		finally:
			scope.clear()
			active.reset(token)
			save_frames.checkpoint()

	replace(cleanup, rollback, "reached", dispatch)
	replace(cleanup, rollback, "reached_vars", start)
	replace(
		cleanup,
		log_type,
		"purge_unreachable",
		diagnostics.measure_ui(api.write_log, "history purge", run),
	)
