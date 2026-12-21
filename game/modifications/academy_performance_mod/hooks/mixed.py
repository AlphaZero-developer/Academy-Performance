"""Штатный генератор для смешанных списков и миграции старых сохранений."""

import functools
from collections.abc import Mapping

from ..bridge.layout import Response, Row
from ..rules import DAY
from ..scratch import _local


def install(store, hooks):
	context = hooks.rnpc_routine_context
	advance = hooks._rnpc_routine_advance
	plan = hooks._rnpc_routine_plan
	deadline = hooks.rnpc_routine_deadline

	@functools.wraps(context)
	def tick_context(actor, npc, now=None, forecast=False, shared=None):
		batch = getattr(_local, "active", None)
		if batch and shared is not None and not forecast and now == batch.now:
			row = batch.rows.get(id(npc))
			if row and batch.out[row[Row.OFFSET] + Response.VALID] == 1:
				return dict(
					_batch=batch,
					locked=row[Row.LOCKED],
					school_locations=shared["school"],
					hour=now % DAY // 60,
					day=batch.day % 7 + 1,
					rain=store.is_rain,
					init_history=not row[Row.PREVIOUS],
					observed_until=now,
				)
		return context(actor, npc, now, forecast, shared)

	@functools.wraps(advance)
	def tick_advance(npc, state, now, ctx):
		batch = ctx.get("_batch")
		if batch is None:
			return advance(npc, state, now, ctx)
		row = batch.rows[id(npc)]
		if row[Row.PHASE] == 0:
			if (
				type(state) is dict
				and state.get("legacy_home_checked")
				and "legacy_home_until" not in state
			):
				state = state.copy()
			else:
				state = store._rnpc_routine_home_migration(npc, state, now)

			applied = state.get("applied") or {}
			if (
				applied.get("kind") in ("lesson", "school_break", "meal")
				and batch.ar._num(applied.get("until")) > now
			):
				first = batch.advance(npc, state, now, ctx)
				state["attendance"] = first["attendance"]
			state["profile"] = row[Row.PROFILE]
			row[Row.PHASE] = 1
			return state
		result = batch.advance(npc, state, now, ctx)

		result["applied"] = getattr(store, "dict", dict)(state["applied"])
		for key in (
			"outing",
			"capacity_until",
			"capacity_hold",
			"legacy_home_checked",
			"legacy_home_until",
		):
			if key in state:
				value = state[key]
				result[key] = (
					getattr(store, "dict", dict)(value) if isinstance(value, Mapping) else value
				)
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
		if not row or row[Row.PHASE] < 2:
			return deadline(actor, npc, now)
		ctx = empty_context
		if "_group_activity_until" in npc or "_group_activity_cooldown" in npc:
			ctx = {}
			clock = store.academy_activity_clock()
			for key, field in (
				("_group_activity_until", "group_until"),
				("_group_activity_cooldown", "group_cooldown"),
			):
				value = npc.get(key)
				if isinstance(value, (int, float)) and value > clock:
					ctx[field] = now + int(value - clock)
		return batch.next_update(npc, npc["_routine_state"], now, ctx)

	hooks.rnpc_routine_context = tick_context
	hooks._rnpc_routine_advance = tick_advance
	hooks._rnpc_routine_plan = tick_plan
	hooks.rnpc_routine_deadline = tick_deadline
