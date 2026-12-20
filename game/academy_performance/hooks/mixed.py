"""Штатный генератор для смешанных списков и миграции старых сохранений."""

import functools
from ..scratch import _local
from collections.abc import Mapping


def install(s):
	context = s.rnpc_routine_context
	advance = s._rnpc_routine_advance
	plan = s._rnpc_routine_plan
	deadline = s.rnpc_routine_deadline

	@functools.wraps(context)
	def tick_context(actor, npc, now=None, forecast=False, shared=None):
		batch = getattr(_local, "active", None)
		if batch and shared is not None and not forecast and now == batch.now:
			row = batch.rows.get(id(npc))
			if row and batch.out[row[0] + 43] == 1:
				return dict(
					_batch=batch,
					locked=row[7],
					school_locations=shared["school"],
					hour=now % 1440 // 60,
					day=batch.day % 7 + 1,
					rain=s.is_rain,
					init_history=not row[6],
					observed_until=now,
				)
		return context(actor, npc, now, forecast, shared)

	@functools.wraps(advance)
	def tick_advance(npc, state, now, ctx):
		batch = ctx.get("_batch")
		if batch is None:
			return advance(npc, state, now, ctx)
		row = batch.rows[id(npc)]
		if row[5] == 0:
			if (
				type(state) is dict
				and state.get("legacy_home_checked")
				and "legacy_home_until" not in state
			):
				state = state.copy()
			else:
				state = s._rnpc_routine_home_migration(npc, state, now)

			applied = state.get("applied") or {}
			if (
				applied.get("kind") in ("lesson", "school_break", "meal")
				and batch.ar._num(applied.get("until")) > now
			):
				first = batch.advance(npc, state, now, ctx)
				state["attendance"] = first["attendance"]
			state["profile"] = row[1]
			row[5] = 1
			return state
		result = batch.advance(npc, state, now, ctx)

		result["applied"] = getattr(s, "dict", dict)(state["applied"])
		for key in (
			"outing",
			"capacity_until",
			"capacity_hold",
			"legacy_home_checked",
			"legacy_home_until",
		):
			if key in state:
				v = state[key]
				result[key] = getattr(s, "dict", dict)(v) if isinstance(v, Mapping) else v
		return result

	@functools.wraps(plan)
	def tick_plan(actor, npc, state, now, ctx, result=None):
		batch = ctx.get("_batch")
		if batch is not None and result is None:
			result = batch.decision(npc, state, now, ctx)
			if result["kind"] not in ("free", "meal") or (
				state.get("capacity_until", now) <= now and not state.get("outing")
			):
				return result
		return plan(actor, npc, state, now, ctx, result)

	empty_context = {}

	@functools.wraps(deadline)
	def tick_deadline(actor, npc, now):
		batch = getattr(_local, "active", None)
		row = batch.rows.get(id(npc)) if batch and batch.now == now else None
		if not row or row[5] < 2:
			return deadline(actor, npc, now)
		ctx = empty_context
		if "_group_activity_until" in npc or "_group_activity_cooldown" in npc:
			ctx = {}
			clock = s.academy_activity_clock()
			for key, field in (
				("_group_activity_until", "group_until"),
				("_group_activity_cooldown", "group_cooldown"),
			):
				v = npc.get(key)
				if isinstance(v, (int, float)) and v > clock:
					ctx[field] = now + int(v - clock)
		return batch.next_update(npc, npc["_routine_state"], now, ctx)

	s.rnpc_routine_context = tick_context
	s._rnpc_routine_advance = tick_advance
	s._rnpc_routine_plan = tick_plan
	s.rnpc_routine_deadline = tick_deadline
