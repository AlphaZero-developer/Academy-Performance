"""Read-only predictions for the verified 0.984 scheduler."""
import marshal

from .bridge.records import _reader
from .diagnostics import stats
from .parallel import MIN_ROWS

_FIELDS = ("id_npc activity location_npc work_of_RNPCs is_this_teacher night_walk "
           "school_class_npc class_npc school_absenteeism character_trait bravery depravity "
           "is_this_milf mood_of_RNPCs smoking_npc exposure_to_crime gender_npc "
           "love_for_cute_things npcs_injurys common_cold is_ill permanently_in_home "
           "club_npc_name").split()
_MISSING = object()


def snapshot(state, read):
    # Capture only fields read by advance and decision. Do not retain game objects.
    p = state["profile"]
    if (type(p) is not dict or p.get("leisure_version") != 2 or not state.get("legacy_home_checked")
            or "legacy_home_until" in state or read("routine_places")):
        return None
    data = {}
    for key in _FIELDS:
        v = read(key, _MISSING)
        if v is not _MISSING:
            data[key] = v
    for name, fields in (("appearance", ("depravity",)), ("npc_stats", ("forces","agility","stamina","science"))):
        values = read(name)
        if values:
            data[name] = {k: values.get(k) for k in fields if k in values}
    old = state.copy()
    for name in ("capacity_hold", "outing"):
        old.pop(name, None)
    if "applied" in old:
        old["applied"] = dict(old["applied"])
    return marshal.dumps((data, old), 2)


def deadline_key(npc, state, now, ctx):
    p = state["profile"]
    a = state["attendance"]
    return (now, p["sleep_start"], p["sleep_duration"], p["sleep_need"], p["meal_start"],
            p["meal_duration"], p["school_meal_start"], p["school_meal_duration"], p.get("work"),
            state.get("awake_until"), state.get("legacy_home_until"), state.get("capacity_until"),
            (state.get("outing") or {}).get("until"), state["observed"].get("until"),
            state["applied"].get("until"), a.get("attend"), a.get("arrival"), state["known_history"],
            state["debt"], tuple(state["sleep_log"]), ctx.get("locked"), ctx.get("cohabiting"),
            ctx.get("school_day"), npc.get("gender_npc"))


def compute(ar, header, payload):
    data, state = marshal.loads(payload)
    now = header["now"]
    ctx = dict(header, school_location=ar._classroom(data),
               observed_until=(state.get("observed") or {}).get("until", now))
    result = ar.advance(data, state, now, ctx)
    plan = ar.decision(data, result, now, ctx)
    # The game remains authoritative for movement, capacity, and group outings.
    moved = dict(data, location_npc=plan["location"])
    moved["activity"] = plan["activity"] or (0 if plan["location"] != data.get("location_npc")
                                              else data.get("activity"))
    final = ar.advance(moved, dict(result, applied=plan), now, dict(ctx, observed_until=plan["until"]))
    final["applied"] = plan
    if "capacity_until" in state:
        final["capacity_until"] = state["capacity_until"]
    key = deadline_key(moved, final, now, ctx)
    due = ar.next_update(moved, final, now, ctx)
    del final["applied"]
    final.pop("capacity_until", None)
    return result, plan, final, key, due, ctx["school_location"], ctx["observed_until"]


class Batch:
    def __init__(self, pool, roster, now):
        self.pool, self.roster, self.now = pool, roster, now
        self.misses = 0
        self.inputs = {}
        self.ready = {}
        self.deadlines = {}
        self.plan = self.second = None

    def start(self, ctx):
        roster, self.roster = self.roster, None
        if not self.pool.force and not ctx.get("minute_precision"):
            return
        if ctx.get("manual") or ctx.get("manual_intervals") or ctx.get("init_history"):
            return
        header = dict(ctx, venue_hours=dict(ctx["venue_hours"]), locked=False, cohabiting=False)
        self.header = marshal.loads(marshal.dumps(header))
        for _, npc in roster:
            read = _reader(npc)
            state = read("_routine_state")
            if type(state) is not dict or not state or state.get("updated_at") == self.now:
                continue
            if not self.pool.force:
                last = state.get("updated_at")
                if (type(last) is not int or not 30 <= self.now - last <= 60
                        or last < self.pool.runtime._continuous_since):
                    continue
            try:
                payload = snapshot(state, read)
                if payload is not None:
                    self.inputs[id(npc)] = payload
            except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
                continue
        if len(self.inputs) >= MIN_ROWS:
            pending = self.pool.dispatch(list(self.inputs.items()), self.header)
            if pending is not None:
                self.ready = pending

    def take(self, npc, state, now, ctx):
        try:
            if now != self.now:
                return None
            if self.roster is not None:
                self.start(ctx)
            if self.second is not None:
                target, prior, original, plan, final, work, teacher, actor = self.second
                self.second = None
                if (target is npc and prior is state and original is ctx and state.get("applied") == plan
                        and ctx.get("observed_until") == plan["until"]
                        and npc.get("id_npc") == actor and npc.get("work_of_RNPCs") == work
                        and npc.get("is_this_teacher") == teacher
                        and npc.get("activity") == final["observed"]["activity"]
                        and npc.get("location_npc") == final["observed"]["location"]):
                    stats["batch_second"] += 1
                    return final
            item = self.ready.pop(id(npc), None)
            if item is None:
                if id(npc) in self.inputs and self.misses < 160:
                    self.misses += 1
                    if self.misses % 8 == 0:
                        for event in self.pool.pending:
                            if not event.is_set():
                                event.wait(.0001)
                                break
                return None
            result, plan, final, key, due, school, until = item
            expected = dict(self.header, school_location=school, observed_until=until)
            if ctx != expected or snapshot(state, _reader(npc)) != self.inputs[id(npc)]:
                return None
            self.plan = (npc, result, ctx, plan)
            self.second = (npc, result, ctx, plan.copy(), final, npc.get("work_of_RNPCs"),
                           npc.get("is_this_teacher"), npc.get("id_npc"))
            self.deadlines[id(npc)] = key, due
            stats["batch_first"] += 1
            return result
        except Exception:
            stats["batch_fallback"] += 1
            return None
