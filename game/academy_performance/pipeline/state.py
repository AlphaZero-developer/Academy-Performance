"""Восстановление числовых типов и независимых копий истории для rollback."""

from ..bridge.records import _reader
from ..diagnostics import stats


_REASONS = ("regular", "late_choice", "recovery_then_school", "oversleep", "full_day_skip")


def advance(self, npc, old, now, ctx, applied_override=None, read=None):
	row = self.rows[id(npc)]
	idx, p, resp, club, campus, phase, prev, locked = row
	o = self.out
	if o[idx + 43] != 1 or bool(ctx.get("locked")) != locked or ctx.get("manual_intervals"):
		raise ValueError("unsupported state")
	if not phase and old.get("updated_at") != prev.get("updated_at"):
		raise ValueError("changed state")
	if phase > 1 and old.get("updated_at") != now:
		raise ValueError("stale batch")
	last = old.get("updated_at", now)
	logs = [(int(o[j]), int(o[j + 1])) for j in range(idx + 17, idx + 17 + int(o[idx + 16]) * 2, 2)]
	if phase:
		p = _copy_profile(p)
	pressure, debt, fatigue = o[idx], o[idx + 1 + 2 * bool(phase)], o[idx + 2 + 2 * bool(phase)]
	bounds = int(o[idx + 41 + bool(phase)])
	read = read or _reader(npc)
	loc, activity = read("location_npc"), read("activity")
	observed = {
		"at": now,
		"locked": locked,
		"asleep": activity == 126 and loc in self.ar._PRIVATE and not locked,
		"location": loc,
		"activity": activity,
		"until": int(ctx["observed_until"]),
	}
	result = dict(
		version=1,
		profile=p,
		updated_at=now,
		sleep_log=logs,
		known_history=bool(o[idx + 5]),
		debt=int(debt) if bounds & 2 or debt == 4320 else debt,
		sleep_pressure=int(pressure) if bounds & 1 else pressure,
		fatigue=int(fatigue) if bounds & 4 else fatigue,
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
	if saved.get("day") == self.day and saved.get("policy_version") == 2:
		att = dict(saved)
	elif now % 1440 >= 480:
		att = dict(
			policy_version=2,
			day=self.day,
			attend=bool(o[idx + 6]),
			arrival=int(o[idx + 7]),
			planned_arrival=int(o[idx + 8]),
			reason=_REASONS[int(o[idx + 9])],
			rested=int(o[idx + 10]),
			responsibility=resp,
			chance=o[idx + 11],
		)
	else:
		att = {}
	applied = applied_override or old.get("applied") or {}
	if (
		att.get("attend")
		and applied.get("kind") in ("lesson", "school_break", "meal")
		and applied.get("location") == loc
		and self.ar._num(applied.get("until")) > now
		and (str(loc).startswith("school_class") or loc in ctx["school_locations"])
	):
		att.setdefault("arrived_at", now)
	result["attendance"] = att
	row[5] += 1
	stats["advance"] += 1
	return result


def _copy_profile(profile):
	# Предыдущий профиль может оставаться доступным из журнала отката.
	result = profile.copy()
	result["place_weights"] = profile["place_weights"].copy()
	if profile.get("work"):
		result["work"] = dict(profile["work"])
	return result
