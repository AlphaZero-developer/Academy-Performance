"""Восстановление числовых типов и независимых копий истории для rollback."""

from ..bridge.layout import Response, Row
from ..bridge.records import _reader
from ..diagnostics import stats
from ..rules import (
	DAY,
	MAX_PRESSURE,
	POLICY_VERSION,
	PROFILE_VERSION,
	SCHOOL_START,
	Activity,
)

# Биты integer_mask из sleep/fatigue.rs сохраняют типы чисел при откате.
_INT_PRESSURE = 1
_INT_DEBT = 2
_INT_FATIGUE = 4

_REASONS = ("regular", "late_choice", "recovery_then_school", "oversleep", "full_day_skip")


def advance(self, npc, old, now, ctx, applied_override=None, read=None):
	row = self.rows[id(npc)]
	offset, profile, responsibility, _, _, phase, previous, locked = row
	output = self.out
	if (
		output[offset + Response.VALID] != 1
		or bool(ctx.get("locked")) != locked
		or ctx.get("manual_intervals")
	):
		raise ValueError("unsupported state")
	if not phase and old.get("updated_at") != previous.get("updated_at"):
		raise ValueError("changed state")
	if phase > 1 and old.get("updated_at") != now:
		raise ValueError("stale batch")
	last = old.get("updated_at", now)
	start = offset + Response.SLEEP_LOG
	end = start + 2 * int(output[offset + Response.SLEEP_COUNT])
	logs = [(int(output[position]), int(output[position + 1])) for position in range(start, end, 2)]
	if phase:
		profile = _copy_profile(profile)
	# Игра повторно вызывает advance после применения решения. Для второго
	# вызова Rust уже рассчитал усталость с учётом обновлённой истории.
	pressure = output[offset + Response.PRESSURE]
	if phase:
		debt = output[offset + Response.REPEATED_DEBT]
		fatigue = output[offset + Response.REPEATED_FATIGUE]
		integer_mask = int(output[offset + Response.REPEATED_INTEGER_MASK])
	else:
		debt = output[offset + Response.DEBT]
		fatigue = output[offset + Response.FATIGUE]
		integer_mask = int(output[offset + Response.INTEGER_MASK])
	read = read or _reader(npc)
	location, activity = read("location_npc"), read("activity")
	observed = {
		"at": now,
		"locked": locked,
		"asleep": activity == Activity.SLEEP and location in self.ar._PRIVATE and not locked,
		"location": location,
		"activity": activity,
		"until": int(ctx["observed_until"]),
	}
	result = dict(
		version=PROFILE_VERSION,
		profile=profile,
		updated_at=now,
		sleep_log=logs,
		known_history=bool(output[offset + Response.KNOWN_HISTORY]),
		debt=int(debt) if integer_mask & _INT_DEBT or debt == MAX_PRESSURE else debt,
		sleep_pressure=int(pressure) if integer_mask & _INT_PRESSURE else pressure,
		fatigue=int(fatigue) if integer_mask & _INT_FATIGUE else fatigue,
		observed=observed,
		initialized_at=old.get("initialized_at", now),
		estimated_until=old.get(
			"estimated_until", now if ctx.get("init_history") and phase == 1 else None
		),
		awake_since=int(old.get("awake_since", last)),
		awake_until=int(old.get("awake_until", 0)),
		last_sleep_end=logs[-1][1] if logs else old.get("last_sleep_end"),
	)
	saved = old.get("attendance") or {}
	if saved.get("day") == self.day and saved.get("policy_version") == POLICY_VERSION:
		attendance = dict(saved)
	elif now % DAY >= SCHOOL_START:
		attendance = dict(
			policy_version=POLICY_VERSION,
			day=self.day,
			attend=bool(output[offset + Response.ATTENDS]),
			arrival=int(output[offset + Response.ARRIVAL]),
			planned_arrival=int(output[offset + Response.PLANNED_ARRIVAL]),
			reason=_REASONS[int(output[offset + Response.REASON])],
			rested=int(output[offset + Response.REST]),
			responsibility=responsibility,
			chance=output[offset + Response.CHANCE],
		)
	else:
		attendance = {}
	applied = applied_override or old.get("applied") or {}
	if (
		attendance.get("attend")
		and applied.get("kind") in ("lesson", "school_break", "meal")
		and applied.get("location") == location
		and self.ar._num(applied.get("until")) > now
		and (str(location).startswith("school_class") or location in ctx["school_locations"])
	):
		attendance.setdefault("arrived_at", now)
	result["attendance"] = attendance
	row[Row.PHASE] += 1
	stats["advance"] += 1
	return result


def _copy_profile(profile):
	# Предыдущий профиль может оставаться доступным из журнала отката.
	result = profile.copy()
	result["place_weights"] = profile["place_weights"].copy()
	if profile.get("work"):
		result["work"] = dict(profile["work"])
	return result
