"""Совмещает границу расписания с текущими ограничениями игры."""

import math
from ..diagnostics import stats


def next_update(self, npc, state, now, ctx):
	row = self.rows[id(npc)]
	if row[5] < 2:
		raise ValueError("incomplete")
	deadline = int(self.out[row[0] + 15])
	applied = state.get("applied")
	until = applied.get("until", now + 1) if applied else now + 1
	if until <= now:
		return now + 1
	if not ctx and "outing" not in state and "legacy_home_until" not in state:
		if until < deadline:
			deadline = math.ceil(until)
		attendance = state["attendance"]
		arrival = attendance.get("arrival") if attendance.get("attend") else None
		for v in (
			state.get("awake_until"),
			arrival,
			state.get("capacity_until"),
			state["observed"]["until"],
		):
			if v is not None and v != until and now < v < deadline:
				deadline = math.ceil(v)
		stats["next_update"] += 1
		return deadline
	for v in (
		until,
		state.get("awake_until"),
		state.get("legacy_home_until"),
		state.get("capacity_until"),
		(state.get("outing") or {}).get("until"),
		state["observed"]["until"],
		ctx.get("group_until"),
		ctx.get("group_cooldown"),
		state["attendance"].get("arrival") if state["attendance"].get("attend") else None,
	):
		if v is not None and now < v < deadline:
			deadline = math.ceil(v)
	stats["next_update"] += 1
	return deadline
