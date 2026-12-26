import json, hashlib, time, sys, os, random, statistics
from pathlib import Path


def run(api):
    s = api.store
    assert Path(api.config.basedir).resolve() in Path(api.config.savedir).resolve().parents
    mod = sys.modules.get("ap_npc") or sys.modules.get("modifications.academy_performance_mod.ap_npc")
    api.write_log("AP mode " + str(mod))
    api.execute_default_statement(True)
    s.quest_giver_list = api.revertable.RevertableList()
    s.list_for_doesnt_show_RNPCs = api.revertable.RevertableList()
    s.what_are_doing = api.revertable.RevertableDict()
    api.random.reset()
    api.random.seed(123456)
    random.seed(123456)
    roster = []
    for i in range(1,401):
        actor = "npc" + str(i)
        npc = api.revertable.RevertableDict(id_npc=i, activity=0, location_npc="home",
                    romantic_partner=0, npc_activity=0, gender_npc=i%2+1, npc_stats=api.revertable.RevertableDict(), appearance=api.revertable.RevertableDict(),
                    school_absenteeism=i%100, class_npc=i%3+1, work_of_RNPCs="medical" if i%10==0 else None)
        setattr(s, actor, npc)
        roster.append((actor,npc))
    s.number_npc_max = len(roster)
    s.procent_npc_generate = 100
    s.academy_distribution_runtime.reset()
    timings = []
    hashes = []
    deadlines = []
    if os.getenv("PROFILE_AP"):
        import _lsprof
        profile = _lsprof.Profiler(subcalls=False)
        profile.enable()
    for now in range(60,1441,60):
        if os.getenv("AP_PRECISE"):
            # Simulate a full batch of NPCs deferred during continuous minute ticks.
            s.academy_distribution_runtime._last_now = now - 1
            s.academy_distribution_runtime._continuous_since = 0
        start = time.perf_counter()
        s.rnpc_routine_tick(roster, now=now, full_roster=True)
        timings.append(round((time.perf_counter()-start)*1000,3))
        rows = [(a,n["location_npc"],n["activity"],n.get("_routine_state"),n.get("_routine_fatigue")) for a,n in roster]
        payload = json.dumps((rows,api.random.getstate()), sort_keys=True, default=str)
        deadlines.append(sorted(s.academy_distribution_runtime._due.items()))
        hashes.append(hashlib.sha256(payload.encode()).hexdigest())
    if os.getenv("PROFILE_AP"):
        profile.disable()
        results = [(round(item.inlinetime,4),round(item.totaltime,4), item.callcount, (
            Path(item.code.co_filename).name + ":" + item.code.co_name if hasattr(item.code, "co_name") else str(item.code)
        )) for item in profile.getstats()]
        Path(__file__).with_suffix(".profile").write_text("\n".join(map(str,sorted(results,reverse=True))))
    api.write_log("AP tick " + str((statistics.median(timings),sum(timings),timings)))
    api.write_log("AP counters " + str(mod.stats if mod else "game"))
    api.write_log("AP deadlines " + hashlib.sha256(repr(deadlines).encode()).hexdigest())
    api.write_log("AP digest " + hashlib.sha256(str(hashes).encode()).hexdigest())
    assert all(n.get("_routine_state") for a,n in roster)
    saves = s.academy_npc_persistence
    slot = next(iter(saves._AUTOSAVE_PRIORITIES))
    for i in range(3):
        start = time.perf_counter()
        saves.save_slots(api, (slot,), screenshot=None)
        capture = time.perf_counter()
        saves.flush_saves()
        api.write_log("AP save " + str((round(1000*(capture-start),2),round(1000*(time.perf_counter()-start),2))))
    import zipfile
    from renpy.compat.pickle import loads
    with zipfile.ZipFile(Path(api.config.savedir) / (slot + "-LT1.save")) as saved:
        assert saved.testzip() is None
        payload = saved.read("log")
        assert b"ap_npc" not in payload and b"academy_performance_mod" not in payload
        restored, history = loads(payload)
        assert type(history) is type(api.game.log)
        for actor, npc in roster:
            assert restored["store." + actor]["_routine_state"] == npc["_routine_state"]
    if mod and getattr(mod, "schedule", None):
        assert mod.stats["advanced"] >= 2 * len(roster) * 23
    api.write_log("AP QA PASS")
