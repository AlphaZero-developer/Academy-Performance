"""Сокращение временных объектов внутри одного тика расписания 0.984."""

from collections.abc import Mapping
from functools import lru_cache, wraps

from ..bridge.records import _reader
from ..scratch import _local
from ..diagnostics import stats
from . import replace, known_source


@lru_cache(maxsize=32)
def _available(candidates):
    return tuple(place for place in candidates if place != "nudist_beach")


@lru_cache(maxsize=32)
def _strings(candidates):
    return all(type(v) is str for v in candidates)


def install(store, hooks):
    original = hooks.rnpc_routine_context
    advance = hooks._rnpc_routine_advance
    if any(getattr(fn, "__globals__", None) is not vars(store) for fn in (original, advance)):
        return
    ar = store.academy_npc_routines
    runtime = store.academy_distribution_runtime

    from ..parallel import SOURCE
    deadline = hooks.rnpc_routine_deadline

    @wraps(deadline)
    def next_time(actor, npc, now, shared=None):
        if (not getattr(_local, "active", False) or shared is None
                or type(now) is not int or "npc_mind" not in shared or "npc_life" not in shared):
            return deadline(actor, npc, now, shared)
        read = _reader(npc)
        state = read("_routine_state")
        schedules = getattr(store, "what_are_doing", None)
        if (type(state) is not dict or not state or (isinstance(schedules, Mapping) and actor in schedules)
                or read("_group_activity_until") or read("_group_activity_cooldown")):
            return deadline(actor, npc, now, shared)
        locked = store.rnpc_activity_movement_locked(actor, npc, shared["protected"])
        locked = locked or bool(read("in_treatment") or read("is_hospitalized"))
        living = getattr(store, "RNPC_for_cohabitation", None)
        partner = (isinstance(living, Mapping) and living.get("state") is True
                   and store.rnpc_roster_actor_key(living.get("id")) == actor)
        day, week = shared["date"]["day"], shared["date"]["week"]
        ctx = dict(now=now, locked=locked, cohabiting=partner,
                   school_day=day < 6 and (week, day) not in ((2, 5), (3, 1)))
        batch = getattr(_local, "batch", None)
        if batch and id(npc) in batch.deadlines:
            from ..batch import deadline_key
            key, due = batch.deadlines.pop(id(npc))
            try:
                if key == deadline_key(npc, state, now, ctx):
                    stats["batch_due"] += 1
                    return due
            except (TypeError, KeyError, AttributeError):
                pass
        if not partner:
            try:
                due = simple_deadline(ar, state, now, locked)
                if due is not None:
                    return due
            except (TypeError, KeyError, ValueError, AttributeError, OverflowError):
                pass
        return ar.next_update(npc, state, now, ctx)

    if (getattr(deadline, "__globals__", None) is vars(store)
            and getattr(deadline, "_academy_accepts_shared", False)
            and known_source(ar, {SOURCE}) and getattr(ar.next_update, "__globals__", None) is vars(ar)):
        hooks.rnpc_routine_deadline = next_time

    @wraps(original)
    def context(actor, npc, now=None, forecast=False, shared=None):
        if (not getattr(_local, "active", False) or forecast or type(now) is not int
                or shared is None or "npc_mind" not in shared or "npc_life" not in shared):
            return original(actor, npc, now, forecast, shared)
        schedules = getattr(store, "what_are_doing", None)
        if isinstance(schedules, Mapping) and actor in schedules:
            return original(actor, npc, now, forecast, shared)
        candidates = shared["candidates"]
        try:
            valid = type(candidates) is tuple and _strings(candidates)
        except TypeError:
            valid = False
        if not valid:
            return original(actor, npc, now, forecast, shared)
        read = _reader(npc)
        locked = store.rnpc_activity_movement_locked(actor, npc, shared["protected"])
        locked = locked or bool(read("in_treatment") or read("is_hospitalized"))
        state = read("_routine_state")
        observed = state.get("observed") if isinstance(state, Mapping) else None
        boundary = (store.rnpc_routine_number(observed.get("until"), now)
                    if isinstance(observed, Mapping) else now)
        allowed = store.rnpc_nudist_allowed(npc)
        living = getattr(store, "RNPC_for_cohabitation", None)
        partner = (isinstance(living, Mapping) and living.get("state") is True
                   and store.rnpc_roster_actor_key(living.get("id")) == actor)
        date = shared["date"]
        day, week = date["day"], date["week"]
        # Временный контекст не попадает в состояние NPC и журнал отката.
        return dict(date, now=now, locked=locked, manual={}, manual_intervals=(),
                    school_day=day < 6 and (week, day) not in ((2, 5), (3, 1)),
                    school_location=store.rnpc_classroom(npc), school_locations=shared["school"],
                    rain=bool(store.is_rain), outdoor_locations=tuple(store.open_location_for_rain),
                    venue_hours=shared["venue_hours"], location_candidates=candidates,
                    available_locations=candidates if allowed else _available(candidates),
                    nudist_allowed=allowed, sleep_location="apartament", autonomous=True,
                    minute_precision=runtime.precision(npc, now),
                    init_history=not isinstance(state, Mapping) or not state,
                    cohabiting=partner, observed_until=boundary, npc_life=shared["npc_life"],
                    npc_mind=shared["npc_mind"], life_anchor=store.rnpc_routine_now())

    @wraps(advance)
    def update(npc, state, now, context):
        # Игра копирует состояние перед миграцией. Если миграция завершена,
        # advance только читает его и возвращает независимый словарь.
        if (not getattr(_local, "active", False) or type(state) is not dict
                or not state.get("legacy_home_checked") or "legacy_home_until" in state
                or type(state.get("profile")) is not dict
                or state["profile"].get("leisure_version") != ar.POLICY_VERSION
                or not getattr(ar.advance, "_ap_schedule", False)):
            return advance(npc, state, now, context)
        batch = getattr(_local, "batch", None)
        result = batch.take(npc, state, now, context) if batch else None
        if result is None:
            result = ar.advance(npc, state, now, context)
        else:
            stats["advanced"] += 1
        for key in ("applied", "outing", "capacity_until", "capacity_hold", "legacy_home_checked"):
            if key in state:
                value = state[key]
                result[key] = store.dict(value) if isinstance(value, Mapping) else value
        return result

    hooks.rnpc_routine_context = context
    hooks._rnpc_routine_advance = update


def accelerate(store, cleanup):
    ar = store.academy_npc_routines
    original = ar.decision

    @wraps(original)
    def decision(npc, state, now, context=None):
        batch = getattr(_local, "batch", None)
        if batch and batch.plan:
            target, result, ctx, plan = batch.plan
            batch.plan = None
            if target is npc and result is state and ctx is context and now == batch.now:
                stats["batch_plan"] += 1
                return plan
        return original(npc, state, now, context)

    replace(cleanup, ar, "decision", decision)


def simple_deadline(ar, state, now, locked):
    # The next hour is always a hard upper bound. Only earlier boundaries matter.
    p = state["profile"]
    if p.get("work") or not state.get("known_history"):
        return None
    applied = state["applied"]["until"]
    if type(applied) is not int:
        return None
    if applied <= now + 1:
        return now + 1
    distance = min(60 - now % 60, applied - now)
    attendance = state["attendance"]
    for end in (state.get("awake_until"), state.get("legacy_home_until"), state.get("capacity_until"),
                (state.get("outing") or {}).get("until"), state["observed"].get("until"),
                attendance.get("arrival") if attendance.get("attend") else None):
        if end is None:
            continue
        if type(end) is not int:
            return None
        if now < end < now + distance:
            distance = end - now
    for start, duration in ((p["sleep_start"], p["sleep_duration"]),
                            (p["meal_start"], p["meal_duration"]),
                            (p["school_meal_start"], p["school_meal_duration"])):
        if type(start) is not int or type(duration) is not int or not 0 < duration < 1440:
            return None
        elapsed = (now - start) % 1440
        delta = duration - elapsed if elapsed < duration else 1440 - elapsed
        if delta < distance:
            distance = delta
    if not locked:
        need = max(1, ar._num(p["sleep_need"], 1))
        rest = ar._sleep_minutes(state, now)
        distance = min(distance, int(abs(rest - need * .30)),
                       int(abs(ar._num(state.get("debt")) - need * .65) / 1.01))
    return now + max(1, distance)
