"""Сводки переключения и счётчики вызовов. Объекты игры здесь не сохраняются."""

import functools
import os
import time
from collections import Counter
from contextlib import contextmanager

stats = Counter()
_enabled = os.environ.get("ACADEMY_NPC_DIAGNOSTICS") != "0"
_seen = set()
_repeats = Counter()
_last = 0.0
try:
	_interval = max(0.0, float(os.environ.get("ACADEMY_NPC_LOG_INTERVAL", "10")))
except ValueError:
	_interval = 10.0


def _write(log, message):
	try:
		log("Academy Performance: " + message)
	except Exception:
		pass


def warn(log, stage, error):
	"""Сразу пишет первую ошибку этапа, одинаковые повторы группирует по причине."""
	global _last
	if not _enabled:
		return
	# Ошибки разбора записи могут содержать значения из сохранения.
	reason = "unsupported batch, using original" if stage == "schedule batch" else "using original"
	if stage == "using Python":
		reason = str(error)
	key = stage, type(error).__name__, reason
	now = time.perf_counter()
	if key not in _seen:
		_seen.add(key)
		_write(log, f"{stage}: {key[1]}: {key[2]}")
		if not _last:
			_last = now
	else:
		_repeats[key] += 1
	flush_due(log)


def flush_due(log):
	"""На границе пакета выводит накопленные повторы по истечении интервала."""
	global _last
	if not _repeats:
		return
	now = time.perf_counter()
	if now - _last < _interval:
		return
	for (stage, kind, message), count in _repeats.items():
		_write(log, f"{stage}: {kind}: {message}, repeats={count}")
	_repeats.clear()
	_last = now


def measure_ui(log, stage, operation, *, counter=None):
	"""Измеряет этап и прирост счётчика stats в основном потоке. Ошибки передаёт выше."""
	if not _enabled:
		return operation
	deadline = None
	calls = failures = objects = 0
	elapsed = 0.0
	active = False

	@functools.wraps(operation)
	def measured(*args, **kwargs):
		nonlocal deadline, calls, failures, elapsed, active, objects
		if active:
			return operation(*args, **kwargs)
		active = True
		if counter is not None:
			before = stats[counter]
		start = time.perf_counter()
		try:
			return operation(*args, **kwargs)
		except Exception as exc:
			failures += 1
			warn(log, stage, exc)
			raise
		finally:
			active = False
			now = time.perf_counter()
			calls += 1
			if counter is not None:
				objects += stats[counter] - before
			elapsed += now - start
			if deadline is None:
				deadline = start + _interval
			if now >= deadline:
				count = f", {counter}={objects}" if counter is not None else ""
				_write(log, f"{stage}: calls={calls}{count}, ms={elapsed * 1000:.2f}, errors={failures}")
				calls = failures = objects = 0
				elapsed = 0.0
				deadline = now + _interval
				flush_due(log)

	return measured


@contextmanager
def transition(log, enabled, count):
	"""Измеряет смену режима. Исключения установки передаёт переключателю."""
	if not _enabled:
		yield
		return
	start = time.perf_counter()
	try:
		yield
	except Exception as exc:
		warn(log, "using Python", exc)
		raise
	now = time.perf_counter()
	flush_due(log)
	state = f"active, Rayon threads={stats['threads']}" if enabled else "disabled"
	_write(log, f"{state}, routes={count}, switch_ms={(now - start) * 1000:.2f}")
