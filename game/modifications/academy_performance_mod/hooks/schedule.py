"""Вычисления на живых данных игры без копирования таблицы NPC."""

import functools

from . import replace
from ..diagnostics import stats

DAY = 1440
_REQUIRED = frozenset(("meal_start", "meal_duration", "meal_location",
                       "school_meal_start", "school_meal_duration"))


def install(ar, cleanup, mapping=dict):
    states = (dict, mapping)

    def owned(name):
        return getattr(getattr(ar, name, None), "__globals__", None) is vars(ar)

    if not owned("advance") or getattr(ar, "DAY", None) != DAY or not owned("_periods"):
        return
    if owned("_map"):
        original_map = ar._map

        def mapping_or_empty(value):
            if type(value) in states:
                return value
            if value is None:
                return {}
            return original_map(value)

        replace(cleanup, ar, "_map", mapping_or_empty)
    original = ar.advance
    periods = ar._periods

    @functools.lru_cache(maxsize=4096)
    def windows(start, end, phase, duration):
        # Обычный интервал короче суток, возможен переход через полночь.
        left = (start - phase) // DAY * DAY + phase
        if left + duration <= start:
            left += DAY
        result = []
        while left < end:
            result.append((max(left, start), min(left + duration, end)))
            left += DAY
        return tuple(result)

    def intervals(start, end, phase, duration):
        if (type(start) is int and type(end) is int and type(phase) is int
                and type(duration) is int and 0 < duration < DAY
                and 0 <= end - start <= 4 * DAY and abs(start) < 2**50 and abs(phase) < 2**50):
            return list(windows(start, end, phase, duration))
        return periods(start, end, phase, duration)

    replace(cleanup, ar, "_periods", intervals)

    if not all(owned(name) for name in ("_profile", "_normal_pressure", "_observation",
            "_lesson_exclusions", "_attendance", "_work_periods", "_minute_pressure_after")):
        return
    if owned("_identity"):
        identity = ar._identity

        @functools.lru_cache(maxsize=8192)
        def number_id(number):
            return "npc" + str(number)

        def fast_id(npc):
            number = npc.get("id_npc")
            if type(number) is int and number >= 0:
                return number_id(number)
            return identity(npc)

        replace(cleanup, ar, "_identity", fast_id)

    if owned("_sleep_minutes"):
        original_sleep = ar._sleep_minutes

        def sleep_minutes(state, end, hours=24):
            if type(state) is dict and type(end) is int and hours == 24:
                previous = state.get("sleep_log")
                if type(previous) in (tuple, list):
                    total, left, last = 0, end - DAY, None
                    for row in previous:
                        if type(row) is not tuple or len(row) != 2:
                            break
                        a, b = row
                        if (type(a) is not int or type(b) is not int or not -(2**49) < a < b < 2**49
                                or last is not None and a < last):
                            break
                        last = b
                        if b > left and a < end:
                            total += min(b, end) - max(a, left)
                    else:
                        return total
            return original_sleep(state, end, hours)

        replace(cleanup, ar, "_sleep_minutes", sleep_minutes)

    if owned("work_at") and owned("_work_spec"):
        work_at = ar.work_at

        def work(npc, state, now, context=None):
            if (type(npc) in states and (context is None or type(context) in states
                    and not context.get("work_schedule")) and not npc.get("work_of_RNPCs")
                    and not npc.get("is_this_teacher")):
                return None
            return work_at(npc, state, now, context)

        replace(cleanup, ar, "work_at", work)

    normal = ar._normal_pressure
    profile = ar._profile

    @functools.lru_cache(maxsize=8192, typed=True)
    def resting(phase, duration, need, minute):
        # Two complete days of uninterrupted cyclic sleep.
        if 0 <= phase < DAY and 0 < duration < DAY:
            value = 0
            cursor = minute - 2 * DAY
            rate = need / DAY
            for a, b in windows(cursor, minute, phase, duration):
                value = min(3 * DAY, max(0, value + (a - cursor) * rate))
                value = min(3 * DAY, max(0, value + (b - a) * (rate - 1)))
                cursor = b
            return min(3 * DAY, max(0, value + (minute - cursor) * rate))
        return normal(dict(sleep_start=phase, sleep_duration=duration, sleep_need=need), minute)

    def fast_profile(npc, state, context):
        saved = state.get("profile") if type(state) in states else None
        if (type(saved) is dict and saved.get("version") == ar.VERSION
                and saved.get("leisure_version") == ar.POLICY_VERSION
                and saved.get("work") is None and not npc.get("work_of_RNPCs")
                and not npc.get("is_this_teacher") and not context.get("work_schedule")
                and type(saved.get("preferred_places")) is tuple
                and type(saved.get("place_weights")) is dict
                and _REQUIRED.issubset(saved.keys())
                and saved.get("actor") == ar._identity(npc)
                and 0 <= ar._num(saved.get("sleep_start"), -1) < DAY
                and 120 <= ar._num(saved.get("sleep_duration"), -1) <= 720
                and 180 <= ar._num(saved.get("sleep_need"), -1) <= 720):
            result = saved.copy()
            result["place_weights"] = saved["place_weights"].copy()
            home = context.get("sleep_location")
            if home and isinstance(home, str):
                result["home_location"] = home
            return result
        return profile(npc, state, context)

    replace(cleanup, ar, "_profile", fast_profile)

    @functools.wraps(original)
    def advance(npc, state, now, context=None):
        if (type(state) in states and state.get("version") == ar.VERSION and context
                and type(now) is int and abs(now) < 2**49
                and type(state.get("updated_at")) is int and 0 <= now - state["updated_at"] <= DAY
                and not context.get("manual_intervals") and not context.get("manual")
                and not context.get("init_history") and type(state.get("profile")) is dict
                and state["profile"].get("actor") == ar._identity(npc)):
            try:
                result = _advance(ar, npc, state, now, context, resting)
            except (TypeError, KeyError, ValueError, AttributeError, IndexError, OverflowError):
                stats["unsupported"] += 1
            else:
                if result is not None:
                    stats["advanced"] += 1
                    return result
        return original(npc, state, now, context)

    advance._ap_schedule = True
    replace(cleanup, ar, "advance", advance)


def _advance(ar, npc, old, now, ctx, resting):
    p = ar._profile(npc, old, ctx)
    phase, duration, need = p["sleep_start"], p["sleep_duration"], p["sleep_need"]
    if type(phase) is not int or type(duration) is not int or type(need) is not int or need < 1:
        return None
    last = old["updated_at"]
    elapsed = now - last
    observed = old.get("observed") or {}
    since = int(ar._num(old.get("awake_since"), last))
    until = int(ar._num(old.get("awake_until"), 0))
    credited = []
    if elapsed and not (ctx.get("locked") or observed.get("locked")):
        asleep = observed.get("asleep")
        boundary = int(ar._num(observed.get("until"), last))
        forced = [(since, until)] if until > last else []
        if (ctx.get("autonomous", True) is not False and (not observed or asleep or boundary < now)
                and not (asleep and boundary >= now)):
            credited = ar._periods(last, now, phase, duration)
            if credited:
                blocked = ar._work_periods(p, last, now, ctx)
                if observed and not asleep and boundary > last:
                    blocked.append((last, boundary))
                if blocked or forced:
                    credited = ar._subtract(credited, blocked + forced)
                if credited and (last // DAY != now // DAY or last % DAY < 900 and now % DAY > 480):
                    lessons = ar._lesson_exclusions(npc, p, old, credited, last, now, ctx)
                    if lessons:
                        credited = ar._subtract(credited, lessons)
        if asleep and boundary > last:
            actual = [(last, min(now, boundary))]
            if forced or p.get("work"):
                actual = ar._subtract(actual, forced + ar._work_periods(p, last, now, ctx))
            credited = ar._merge(credited + actual) if credited else actual

    pressure = ar._clamp(old.get("sleep_pressure", old.get("debt", 0)), 0, 3 * DAY)
    previous = old.get("sleep_log", ())
    precise = bool(ctx.get("minute_precision") and 1 < elapsed <= 60)
    pressure, debt, logs, fatigue = metrics(
        ar, resting, pressure, last, now, credited, need, phase, duration, previous, precise)
    result = dict(version=ar.VERSION, profile=p, updated_at=now, sleep_log=logs,
                  known_history=bool(elapsed or old.get("known_history")), debt=round(debt, 3),
                  sleep_pressure=round(pressure, 3), fatigue=round(fatigue, 3),
                  observed=ar._observation(npc, now, ctx), initialized_at=old.get("initialized_at", now),
                  estimated_until=old.get("estimated_until"), awake_since=since, awake_until=until,
                  last_sleep_end=logs[-1][1] if logs else old.get("last_sleep_end"))
    day = now // DAY
    saved = old.get("attendance") or {}
    if saved.get("day") == day and saved.get("policy_version") == ar.POLICY_VERSION:
        attendance = dict(saved)
    elif now % DAY >= 480:
        attendance = ar._attendance(npc, p, result, day, ctx)
    else:
        attendance = {}
    applied = old.get("applied") or {}
    place = npc.get("location_npc")
    if (attendance.get("attend") and applied.get("kind") in ("lesson", "school_break", "meal")
            and applied.get("location") == place and ar._num(applied.get("until")) > now
            and (str(place).startswith("school_class") or place in ctx.get("school_locations", ()))):
        attendance.setdefault("arrived_at", now)
    result["attendance"] = attendance
    return result


def _history(ar, previous, last, now, credited):
    # Нормализованный журнал заканчивается до начала вычисляемого отрезка.
    start = now - ar.HISTORY
    result = []
    end = None
    for row in previous:
        if type(row) is not tuple or len(row) != 2:
            break
        a, b = row
        if (type(a) is not int or type(b) is not int or not -(2**50) < a < b <= last
                or end is not None and a <= end):
            break
        end = b
        if b > start:
            result.append(row if a >= start else (start, b))
    else:
        if credited and result and result[-1][1] == credited[0][0]:
            result[-1] = (result[-1][0], credited[0][1])
            result.extend(credited[1:])
        else:
            result.extend(credited)
        return result
    return ar._merge((*previous, *credited), start, now)


def metrics(ar, resting, pressure, last, now, credited, need, phase, duration, previous, precise):
    elapsed = now - last
    if precise and 1 < elapsed <= 60:
        pressure = ar._minute_pressure_after(pressure, last, now, credited, need)
    elif credited == [(last, now)]:
        pressure = min(3 * DAY, max(0, pressure + elapsed * (need / DAY - 1)))
    elif credited:
        pressure = ar._pressure_after(pressure, last, now, credited, need)
    else:
        pressure = min(3 * DAY, max(0, pressure + elapsed * (need / DAY)))
    debt = max(0, pressure - resting(phase, duration, need, now % DAY))
    logs = _history(ar, previous, last, now, credited)
    recent = sum(b - max(a, now - DAY) for a, b in logs if b > now - DAY)
    fatigue = ar._clamp(25 * pressure / need + 80 * debt / need + 25 * max(0, 1 - recent / need))
    return pressure, debt, logs, fatigue
