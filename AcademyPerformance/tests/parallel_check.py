"""Regression tests for the optional 0.984 pool. Run with bundled desktop Python."""
import contextlib
import os
import random
import sys
import time
from pathlib import Path
from types import SimpleNamespace as NS

base = Path.cwd()
mod = Path(__file__).resolve().parents[2] / "game/modifications/academy_performance_mod"
sys.path[:0] = [str(mod), str(base / "game/python-packages")]
import academy_npc_routines as ar
import ap_npc
from ap_npc import parallel
from ap_npc.batch import Batch, deadline_key
from ap_npc.hooks.routine import simple_deadline

runtime = NS(_last_now=540, _continuous_since=0)
api = NS(config=NS(basedir=str(base), gamedir=str(base / "game")),
         store=NS(academy_distribution_runtime=runtime))
os.environ.pop("ACADEMY_NPC_PROCESSES", None)
ctx = dict(now=600, observed_until=600, minute_precision=True, venue_hours={}, locked=False,
           school_location="school_class1", cohabiting=False, school_day=True)


def populate():
    roster = []
    for i in range(1, 401):
        npc = dict(id_npc=i, activity=0, location_npc="home", school_absenteeism=i % 100,
                   work_of_RNPCs="medical" if i % 10 == 0 else None)
        state = ar.advance(npc, {}, 540, dict(ctx, init_history=True))
        state["legacy_home_checked"] = True
        npc["_routine_state"] = state
        roster.append(("npc" + str(i), npc))
    return roster


def check_deadlines():
    rng = random.Random(9223)
    npc = dict(id_npc=1)
    state = ar.advance(npc, {}, 520, dict(ctx, init_history=True))
    for _ in range(5000):
        now = rng.randrange(2880)
        locked = bool(rng.getrandbits(1))
        state.update(applied=dict(until=now + rng.randrange(-10, 100)), known_history=True,
                     debt=rng.random()*600, awake_until=now + rng.randrange(-60, 100),
                     attendance=dict(attend=True, arrival=now + rng.randrange(-60, 100)))
        state["observed"]["until"] = now + rng.randrange(-10, 100)
        due = simple_deadline(ar, state, now, locked)
        assert due == ar.next_update(npc, state, now, dict(locked=locked))
    print("5000 deadlines matched")


def await_workers(pool):
    assert all(event.wait(5) for event in pool.pending)
    assert len(pool.children) == 4


def check():
    api.mobile = True
    assert parallel.create(api, str(mod), ar) is None
    api.mobile = False
    os.environ["ACADEMY_NPC_PROCESSES"] = "0"
    assert parallel.create(api, str(mod), ar) is None
    del os.environ["ACADEMY_NPC_PROCESSES"]
    roster = populate()
    pool = parallel.create(api, str(mod), ar)
    assert pool
    with contextlib.ExitStack() as stack:
        stack.callback(pool.close)
        ap_npc.schedule.install(ar, stack)
        assert not pool.eligible(600)
        pool.elapsed = .1
        assert not pool.eligible(600)
        runtime._last_now = 599
        assert pool.eligible(600)
        Batch(pool, roster[:100], 600).start(ctx)
        assert not pool.children
        batch = Batch(pool, roster, 600)
        batch.start(ctx)
        await_workers(pool)
        for i, (_, npc) in enumerate(roster):
            state = npc["_routine_state"]
            if i == 0:
                npc["activity"] = 126
                assert batch.take(npc, state, 600, ctx) is None
                continue
            context = ctx.copy()
            first = batch.take(npc, state, 600, context)
            assert first == ar.advance(npc, state, 600, context)
            plan = batch.plan[-1]
            assert plan == ar.decision(npc, first, 600, context)
            first["applied"] = plan
            context["observed_until"] = plan["until"]
            npc["location_npc"] = plan["location"]
            npc["activity"] = plan["activity"] or 0
            second = batch.take(npc, first, 600, context)
            assert second == ar.advance(npc, first, 600, context)
            second["applied"] = plan
            key, due = batch.deadlines[id(npc)]
            assert key == deadline_key(npc, second, 600, context)
            assert due == ar.next_update(npc, second, 600, context)
        print("worker results, stale inputs and deadline keys matched")
        next(iter(pool.children)).kill()
        Batch(pool, roster, 600).start(ctx)
        for _ in range(150):
            if pool.closed and not pool.children:
                break
            time.sleep(.02)
        assert pool.closed and not pool.children and not pool.eligible(600)
    parallel.IDLE = .5
    with contextlib.ExitStack() as stack:
        pool = parallel.create(api, str(mod), ar)
        stack.callback(pool.close)
        Batch(pool, roster, 600).start(ctx)
        await_workers(pool)
        time.sleep(1)
        assert not pool.children and not pool.lanes
        Batch(pool, roster, 600).start(ctx)
        await_workers(pool)
    print("mobile, disabled, failure, idle shutdown and restart passed")


if __name__ == "__main__":
    check_deadlines()
    check()
