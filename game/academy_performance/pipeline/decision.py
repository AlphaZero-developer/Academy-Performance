"""Соответствие кодов Rust видам занятий и причинам выбора."""

from ..bridge.layout import _HOME
from ..diagnostics import stats


def decision(self, npc, state, now, ctx):
	idx, p, _, club, campus, phase, _, _ = self.rows[id(npc)]
	if phase != 1:
		raise ValueError("order")
	o = self.out
	k, end, j = int(o[idx + 12]), int(o[idx + 13]), int(o[idx + 14])
	result = self.ar._result
	stats["decision"] += 1
	if k == 0:
		return result(
			npc.get("location_npc", _HOME), npc.get("activity", 0), "locked", end, "scene"
		)
	if k == 1:
		return result(p["work"]["locations"][j], 0, "work_break", end, "midshift_break")
	if k == 2:
		return result(p["work"]["locations"][j], p["work"]["activities"][0], "work", end, "shift")
	if k == 3:
		return result(campus[0], 15, "lesson", end, "responsibility_and_rest")
	if k == 4:
		return result(_HOME, 126, "sleep", end, "personal_sleep_window")
	if k == 5:
		return result(_HOME, 126, "sleep", end, "recovery_after_lost_sleep")
	if k == 6:
		return result(_HOME, 123, "home", end, "health_or_home_rule")
	if k == 7:
		return result(
			"canteen" if j else campus[0], 27 if j else 65, "meal", end, "personal_school_meal"
		)
	if k == 8:
		return result(campus[j], None, "school_break", end, "stay_on_campus_between_lessons")
	if k == 9:
		return result(_HOME, 121, "home", end, "personal_hygiene")
	if k == 10:
		return result(_HOME, 123, "home", end, "quiet_hours")
	if k == 11:
		return result(club, None, "free", end, "regular_club")
	if k == 12:
		return result("cafe" if j else _HOME, 65 if j else 122, "meal", end, "personal_meal_window")
	place = _HOME if j == -1 else "nudist_beach" if j == -2 else p["preferred_places"][j]
	return result(place, None, "free", end, "stable_personal_block")
