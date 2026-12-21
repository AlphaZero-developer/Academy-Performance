"""Совмещает границу расписания с текущими ограничениями игры."""

import math

from ..bridge.layout import Response, Row
from ..diagnostics import stats


def next_update(self, npc, state, now, ctx):
	row = self.rows[id(npc)]
	if row[Row.PHASE] < 2:
		raise ValueError("incomplete")
	deadline = int(self.out[row[Row.OFFSET] + Response.DEADLINE])
	applied = state.get("applied")
	until = applied.get("until", now + 1) if applied else now + 1
	if until <= now:
		return now + 1
	if not ctx and "outing" not in state and "legacy_home_until" not in state:
		if until < deadline:
			deadline = math.ceil(until)
		attendance = state["attendance"]
		arrival = attendance.get("arrival") if attendance.get("attend") else None
		for candidate in (
			state.get("awake_until"),
			arrival,
			state.get("capacity_until"),
			state["observed"]["until"],
		):
			if candidate is not None and candidate != until and now < candidate < deadline:
				deadline = math.ceil(candidate)
		stats["next_update"] += 1
		return deadline
	for candidate in (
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
		if candidate is not None and now < candidate < deadline:
			deadline = math.ceil(candidate)
	stats["next_update"] += 1
	return deadline
