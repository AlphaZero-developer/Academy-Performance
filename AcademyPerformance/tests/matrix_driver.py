"""Run inside the isolated Ren'Py test installation only."""
import os, json, time, random, hashlib, sys
from pathlib import Path


def run(api):
    s = api.store
    assert Path(api.config.basedir).resolve() in Path(api.config.savedir).resolve().parents
    path = Path(os.environ["AP_MATRIX_PATH"])
    mode = os.environ["AP_MATRIX_MODE"]
    n = int(os.environ["AP_MATRIX_N"])
    mod = sys.modules.get("ap_npc") or sys.modules.get("modifications.academy_performance_mod.ap_npc")
    assert (mod is None) == (mode == "vanilla")
    if mode == "rayon":
        assert mod.stats["threads"] == 12
    api.execute_default_statement(True)
    s.quest_giver_list = api.revertable.RevertableList()
    s.list_for_doesnt_show_RNPCs = api.revertable.RevertableList()
    s.what_are_doing = api.revertable.RevertableDict()
    api.random.reset()
    api.random.seed(123456)
    random.seed(123456)
    roster = []
    for i in range(1, n+1):
        actor = "npc" + str(i)
        npc = api.revertable.RevertableDict(id_npc=i, activity=0, location_npc="home",
                    romantic_partner=0, npc_activity=0, gender_npc=i%2+1, npc_stats=api.revertable.RevertableDict(), appearance=api.revertable.RevertableDict(),
                    school_absenteeism=i%100, class_npc=i%3+1, work_of_RNPCs="medical" if i%10==0 else None)
        setattr(s, actor, npc)
        roster.append((actor,npc))
    s.number_npc_max = len(roster)
    s.procent_npc_generate = 100
    rt = s.academy_distribution_runtime
    rt.reset()

    def tick(i):
        now = i*60
        rt._last_now = now-1
        rt._continuous_since = 0
        start = time.perf_counter_ns()
        s.rnpc_routine_tick(roster, now=now, full_roster=True)
        return (time.perf_counter_ns()-start)/1e6

    def sync(label):
        (path/label).touch()
        until = time.monotonic()+15
        while not (path/(label+'.ack')).exists():
            time.sleep(.002)
            assert time.monotonic()<until

    warm = [tick(i) for i in range(1,5)]
    assert all(npc.get("_routine_state") for _, npc in roster)
    before = dict(mod.stats) if mod else {}
    (path/"warm.json").write_text(json.dumps([warm,before]))
    sync("begin")
    timings = []
    with (path/"ticks.txt").open("w") as stream:
        for i in range(5,125):
            elapsed = tick(i)
            timings.append(elapsed)
            print(elapsed,file=stream,flush=True)
    sync("end")
    after = dict(mod.stats) if mod else {}
    if mod:
        assert after["rows"]-before["rows"] == n*120
    if mode=="four":
        assert after.get("batch_plan",0)>before.get("batch_plan",0)
    if mode=="rayon":
        assert after["advance"] > before["advance"]
    digest=hashlib.sha256()
    for actor,npc in roster:
        row=(actor,npc["location_npc"],npc["activity"],npc.get("_routine_state"),npc.get("_routine_fatigue"),rt._due.get(actor))
        digest.update(json.dumps(row,sort_keys=True,default=str).encode())
    digest.update(repr(api.random.getstate()).encode())
    (path/"result.json").write_text(json.dumps(dict(ticks=timings,warm=warm,before=before,after=after,digest=digest.hexdigest())))
    api.write_log("AP QA PASS")
