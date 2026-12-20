"""Соответствие кодов Rust видам занятий и причинам выбора."""

from ..bridge.layout import _HOME, Kind, Response
from ..diagnostics import stats
from ..rules import Activity

_HOME_INDEX = -1
_SPECIAL_BEACH_INDEX = -2


def decision(self, npc, state, now, ctx):
	offset, profile, _, club, campus, phase, _, _ = self.rows[id(npc)]
	if phase != 1:
		raise ValueError("decision requires exactly one advance")
	output = self.out
	kind, end, place_index = (
		int(output[offset + Response.KIND]),
		int(output[offset + Response.UNTIL]),
		int(output[offset + Response.PLACE]),
	)
	result = self.ar._result
	stats["decision"] += 1
	if kind == Kind.LOCKED:
		return result(
			npc.get("location_npc", _HOME),
			npc.get("activity", Activity.IDLE),
			"locked",
			end,
			"scene",
		)
	if kind == Kind.WORK_BREAK:
		return result(
			profile["work"]["locations"][place_index],
			Activity.IDLE,
			"work_break",
			end,
			"midshift_break",
		)
	if kind == Kind.WORK:
		return result(
			profile["work"]["locations"][place_index],
			profile["work"]["activities"][0],
			"work",
			end,
			"shift",
		)
	if kind == Kind.LESSON:
		return result(campus[0], Activity.LESSON, "lesson", end, "responsibility_and_rest")
	if kind == Kind.SLEEP:
		return result(_HOME, Activity.SLEEP, "sleep", end, "personal_sleep_window")
	if kind == Kind.RECOVERY:
		return result(_HOME, Activity.SLEEP, "sleep", end, "recovery_after_lost_sleep")
	if kind == Kind.HOME:
		return result(_HOME, Activity.HOME, "home", end, "health_or_home_rule")
	if kind == Kind.SCHOOL_MEAL:
		return result(
			"canteen" if place_index else campus[0],
			Activity.CANTEEN if place_index else Activity.MEAL,
			"meal",
			end,
			"personal_school_meal",
		)
	if kind == Kind.SCHOOL_BREAK:
		return result(
			campus[place_index], None, "school_break", end, "stay_on_campus_between_lessons"
		)
	if kind == Kind.HYGIENE:
		return result(_HOME, Activity.SHOWER, "home", end, "personal_hygiene")
	if kind == Kind.QUIET_HOURS:
		return result(_HOME, Activity.HOME, "home", end, "quiet_hours")
	if kind == Kind.CLUB:
		return result(club, None, "free", end, "regular_club")
	if kind == Kind.MEAL:
		return result(
			"cafe" if place_index else _HOME,
			Activity.MEAL if place_index else Activity.HOME_MEAL,
			"meal",
			end,
			"personal_meal_window",
		)
	# Два служебных значения не являются индексами preferred_places.
	if place_index == _HOME_INDEX:
		place = _HOME
	elif place_index == _SPECIAL_BEACH_INDEX:
		place = "nudist_beach"
	else:
		place = profile["preferred_places"][place_index]
	return result(place, None, "free", end, "stable_personal_block")
