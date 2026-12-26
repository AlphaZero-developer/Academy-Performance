"""Run from the game directory with the embedded Python or a compatible interpreter."""
import contextlib
import importlib.util
import pickle
import random
import statistics
import sys
import time
from pathlib import Path
from types import SimpleNamespace as NS

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path("game/python-packages").resolve()))
import academy_npc_routines as ar


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, file)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


mod = Path("game/modifications/academy_performance_mod")
ap = load("ap_npc", root / mod / "ap_npc.py")
baseline = load("reference", ar.__file__)


def check():
    rng = random.Random(812)
    for i in range(12000):
        now = rng.randrange(0, 1440 * 28)
        last = now - rng.choice([0, 1, 15, 60, 300, 1440, 1500])
        npc = dict(id_npc=i+1, activity=rng.choice([0, 126]), location_npc="home",
                   school_absenteeism=rng.randrange(101), is_this_teacher=i % 11 == 0,
                   work_of_RNPCs=rng.choice([None, None, "police", "medical", {"locations":["park"],"start":9,"end":13}]))
        ctx = dict(observed_until=last + rng.randrange(90), minute_precision=i % 2,
                   locked=i % 17 == 0, autonomous=i % 19 != 0, init_history=True)
        old = baseline.advance(npc, {}, last, ctx)
        if i % 4 == 0:
            old.update(awake_since=last, awake_until=last+30)
        if i % 3 == 0:
            old["sleep_pressure"] = rng.choice([0, 4320, rng.random()*4320])
        ctx.update(init_history=False, observed_until=now)
        if i % 23 == 0:
            ctx["manual_intervals"] = [(last, now, "home", 126)]
        expected = baseline.advance(npc, old, now, ctx)
        got = ar.advance(npc, RD(old) if i % 2 else old, now, ctx)
        assert repr(expected) == repr(got), (i, now, last, [(k, expected[k], got[k]) for k in expected if repr(expected[k]) != repr(got[k])])
        assert got["profile"]["place_weights"] is not old["profile"]["place_weights"]
        if i % 5 == 0:
            for fn in ("decision", "next_update"):
                assert getattr(ar, fn)(npc, got, now, ctx) == getattr(baseline, fn)(npc, expected, now, ctx)
    print("equivalence", ap.stats)


class RD(dict): pass
class RL(list): pass
class Obj: pass


def saves():
    from ap_npc.hooks import frozen, history_columns, history_candidates
    api = NS(revertable=NS(RevertableDict=RD, RevertableList=RL), write_log=print)
    shared = RL([1])
    obj = Obj()
    d = RD(ref=shared)
    obj.d = d
    cyclic = (shared,)
    shared.extend([cyclic, d, obj])
    root = [obj, shared, cyclic, d, {("key", 1): d}, [(str(i), i) for i in range(500)]]
    graph = frozen.capture(root, api, NS(_page=lambda v: None))
    shared.clear()
    d.clear()
    obj.d = None
    data = frozen._encode(graph)
    assert b"ap_npc" not in data
    x, y, z, w, keys, rows = pickle.loads(data)
    assert type(w) is RD and type(y) is RL and x.d is w and w["ref"] is y
    assert y[1] is z and z[0] is y and y[2] is w and y[3] is x and keys[("key", 1)] is w
    assert history_candidates.inspect_fields(rows, "", tuple(k for k,v in rows)) == 2
    assert not history_candidates.inspect_fields([("id_npc", 1)], "id_npc", ())
    assert history_columns.split(rows, [], [], tuple, str)
    alias = rows[-1]
    assert not history_columns.split(rows, [], [], tuple, str)
    print("snapshot and shared references OK")


def bench(now, sleeping):
    runtime = NS(_continuous_since=0, _last_now=now-1, precision=lambda *a: True)
    store = NS(academy_distribution_runtime=runtime, academy_npc_routines=ar,
               location_city=[], location_shopping_center=[], event_of_location_for_school=lambda: [],
               is_rain=False, open_location_for_rain=[], rnpc_activity_venue_hours=lambda: {},
               _rnpc_routine_protected=lambda: set(), rnpc_classroom=lambda n: "school_class1",
               rnpc_nudist_allowed=lambda n: False, rnpc_activity_movement_locked=lambda *a: False)
    ctx = dict(observed_until=now, school_locations=(), minute_precision=True)
    roster = []
    for i in range(1,401):
        npc = dict(id_npc=i, activity=126 if sleeping else 0, location_npc="home")
        npc["_routine_state"] = dict(ar.advance(npc, {}, now-1, dict(ctx, init_history=True)), legacy_home_checked=True)
        roster.append(("npc"+str(i), npc))

    def tick(roster, now, full):
        if False:
            yield
        return [ar.advance(n, n["_routine_state"], now, ctx) for a,n in roster]

    def run(label, fn):
        samples = []
        for i in range(51):
            t = time.perf_counter()
            gen = fn(roster, now, True)
            try:
                next(gen)
            except StopIteration as e:
                rows = e.value
            samples.append((time.perf_counter() - t)*1000)
        print(label, round(statistics.median(samples[5:]), 3), "ms")
        return rows

    print("minute",now)
    ref = run("game", tick)
    with contextlib.ExitStack() as stack:
        ap.schedule.install(ar, stack)
        assert run("portable", tick) == ref
    if len(sys.argv)>1 and sys.argv[1] != "--bench":
        path = Path(sys.argv[1]).resolve()
        old = sys.modules.get("previous") or load("previous", path / "ap_npc.py")
        old.stats.clear()
        hooks = NS(_rnpc_routine_tick_changed_steps=tick)
        old.prepare(store, hooks, path, 12, print, None)
        with contextlib.ExitStack() as stack:
            old.schedule984.install(ar, stack)
            assert run("previous", hooks._rnpc_routine_tick_changed_steps) == ref
            print(old.stats)
            assert old.stats["rows"] == 51*400


def history_bench():
    from ap_npc.hooks import frozen
    import gc
    api = NS(revertable=NS(RevertableDict=RD, RevertableList=RL), write_log=print)
    records = NS(_page=lambda v: None)
    fields = ["field_" + str(i) for i in range(50)]
    rows = [(RD(), [(key, i) for key in fields]) for i in range(6000)]
    def measure(label, capture):
        times = []
        for i in range(7):
            gc.collect()
            gc.disable()
            try:
                begin = time.perf_counter()
                graph = capture()
                times.append(1000 * (time.perf_counter() - begin))
            finally:
                gc.enable()
            assert graph is not None
        print(label, round(statistics.median(times), 3), "ms")
        return graph
    graph = measure("portable history", lambda: frozen.capture(rows, api, records))
    assert pickle.loads(frozen._encode(graph)) == rows
    if "previous" in sys.modules:
        from previous.hooks import frozen as old
        backend, _ = sys.modules["previous"].open_library(Path(sys.argv[1]).resolve())
        graph = measure("previous history", lambda: old.capture(rows, api, records, backend.history_freeze))
        assert pickle.loads(old._encode(graph)) == rows


if __name__ == "__main__":
    with contextlib.ExitStack() as stack:
        ap.schedule.install(ar, stack, RD)
        if "--bench" not in sys.argv:
            check()
            assert ap.stats["advanced"] >= 9905
        saves()
    if "--history" in sys.argv:
        load("previous", Path(sys.argv[1]).resolve() / "ap_npc.py")
        history_bench()
        sys.exit()
    bench(600, False)
    bench(1500, True)
    bench(2100, False)
    history_bench()
