"""Serial full-tick measurements, only in a dedicated QA copy of the game."""
import json, os, shutil, statistics, subprocess, sys, time, traceback
from pathlib import Path
from contextlib import contextmanager

tests = Path(__file__).resolve().parent
repo = tests.parents[1]
base = repo.parent
qa = base/"Academy-Performance-QA"
dest = repo/"dist/matrix"
sys.path.insert(0,str(repo/"dist/monitor-libs"))
import psutil

mod = Path("game/modifications/academy_performance_mod")
sizes = [100,400,1000,2000,5000,10000]
modes = ["vanilla","one","four","rayon"]
dest.mkdir(exist_ok=True)
assert qa.resolve().parent == base and (qa/"game/archive.rpa").is_file()
assert (qa/"game/modifications").resolve() != (base/"game/modifications").resolve()
assert psutil.cpu_count()==12


@contextmanager
def stage():
    backup=dest/"qa-backup"
    backup.mkdir()
    original=qa/mod
    original.rename(backup/"mod")
    driver=qa/"tick_driver.py"
    hook=qa/"game/ap_check.rpy"
    shutil.copy2(driver,backup/driver.name)
    shutil.copy2(hook,backup/hook.name)
    try:
        shutil.copy2(tests/"matrix_driver.py",driver)
        shutil.copy2(tests/"tick_driver.rpy.txt",hook)
        yield
    finally:
        shutil.copy2(backup/driver.name,driver)
        shutil.copy2(backup/hook.name,hook)
        (backup/"mod").rename(original)
        backup.rename(dest/("restored-"+str(time.time_ns())))


def read_cpu(procs):
    vals=[p.cpu_times() for p in procs]
    return sum(t.user+t.system for t in vals)


def measure(p, folder, mode):
    start=time.monotonic()
    while not (folder/"begin").exists():
        assert p.poll() is None and time.monotonic()-start<300, "no ready signal"
        time.sleep(.025)
    parent=psutil.Process(p.pid)
    procs=[parent]+parent.children(recursive=True)
    names=[(proc.pid,proc.name()) for proc in procs]
    print(folder.name,names,flush=True)
    assert sum(name.lower() in ("pythonw.exe","python.exe") for _,name in names)==(5 if mode=="four" else 1)
    rss=[]
    cpu=read_cpu(procs)
    t0=time.perf_counter()
    (folder/"begin.ack").touch()
    last_report=t0
    check=t0
    with (folder/"ram.csv").open("w") as stream:
        print("elapsed_s,rss_bytes,private_bytes,game_rss_bytes",file=stream)
        while not (folder/"end").exists():
            assert p.poll() is None
            memory=[proc.memory_info() for proc in procs]
            stamp=time.perf_counter()
            total=sum(x.rss for x in memory)
            private=sum(x.private for x in memory)
            rss.append((total,private))
            print(round(stamp-t0,5),total,private,memory[0].rss,sep=",",file=stream)
            if stamp-check>2:
                assert {c.pid for c in parent.children(recursive=True)} == {c.pid for c in procs[1:]}
                check=stamp
            if stamp-last_report>60:
                print(folder.name,round(stamp-t0,1),"seconds",len((folder/"ticks.txt").read_text().splitlines()),"ticks",flush=True)
                last_report=stamp
            assert stamp-t0<5400
            time.sleep(.02)
    dt=time.perf_counter()-t0
    used=read_cpu(procs)-cpu
    (folder/"end.ack").touch()
    info=dict(processes=names,seconds=dt,cpu_seconds=used,cpu_pct=used/dt*100/psutil.cpu_count(),
              logical_cpus=psutil.cpu_count(),samples=len(rss),rss_peak=max(x[0] for x in rss),
              private_peak=max(x[1] for x in rss),rss_mean=statistics.mean(x[0] for x in rss))
    (folder/"resources.json").write_text(json.dumps(info,indent=2))


def execute(n,mode):
    folder=dest/f"{n}-{mode}"
    if (folder/"ok").exists():
        return
    if folder.exists():
        folder.rename(dest/("retry-"+folder.name+"-"+str(time.time_ns())))
    folder.mkdir()
    path=qa/mod
    if mode!="vanilla":
        src=base/mod if mode!="rayon" else base/"Mod-Releases/backup-0.1.11"/mod.name
        shutil.copytree(src,path,ignore=shutil.ignore_patterns("*.rpyc","*.pyc","__pycache__"))
        if n==100 and mode=="four":
            for name,old,new in (("ap_npc.py","len(roster) >= 256","len(roster) >= 100"),("parallel.py","MIN_ROWS = 256","MIN_ROWS = 100")):
                f=path/name
                s=f.read_text(encoding="utf8")
                assert old in s
                f.write_text(s.replace(old,new),encoding="utf8")
    env=dict(os.environ, AP_QA_ROOT=str(qa), RENPY_PATH_TO_SAVES=str(qa/"saves"), SDL_AUDIODRIVER="dummy",
             LOCALAPPDATA=str(qa/"local"), APPDATA=str(qa/"local"),AP_MATRIX_MODE=mode,AP_MATRIX_N=str(n),
             AP_MATRIX_PATH=str(folder), ACADEMY_NPC_THREADS="12",ACADEMY_NPC_PROCESSES="4" if mode=="four" else "0",
             ACADEMY_NPC_DISABLE="0")
    try:
        with (folder/"stdout.txt").open("wb") as out:
            p=subprocess.Popen([str(qa/"lib/py3-windows-x86_64/python.exe"),"-B","School.py"],cwd=qa,
                               env=env,stdout=out,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
            try:
                measure(p,folder,mode)
                assert p.wait(120)==0
            finally:
                if p.poll() is None:
                    p.kill()
                    p.wait()
        log=(qa/"log.txt").read_text(encoding="utf8")
        assert "AP QA PASS" in log and "AP QA FAIL" not in log
        row=json.loads((folder/"result.json").read_text())
        print(folder.name,statistics.median(row["ticks"]),row["digest"][:12],flush=True)
        (folder/"ok").touch()
    finally:
        shutil.copy2(qa/"log.txt",folder/"log.txt")
        if path.exists():
            path.rename(folder/"tested-mod")


if __name__=="__main__":
    with stage():
        for i,n in enumerate(sizes):
            for mode in modes[i%4:]+modes[:i%4]:
                try:
                    execute(n,mode)
                except Exception:
                    traceback.print_exc()
                    if not (dest/f"{n}-{mode}/begin").exists():
                        raise
