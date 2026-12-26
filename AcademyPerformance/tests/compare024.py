"""Check 24-tick Ren'Py runs and report median wall time including startup ticks."""
import ast
import json
from pathlib import Path
from statistics import median

root = Path(__file__).resolve().parents[2]
groups = {}
checksums = {}
deadlines = {}
for path in sorted((root / "dist").glob("bench-*.log")):
    _, version, scenario, mode, run = path.stem.split("-")
    lines = path.read_text(encoding="utf-8").splitlines()
    assert "AP QA PASS" in lines and not any("AP QA FAIL" in s for s in lines), path
    digest, = [s.split()[-1] for s in lines if s.startswith("AP digest ")]
    assert checksums.setdefault(scenario, digest) == digest, path
    due = next((s.split()[-1] for s in lines if s.startswith("AP deadlines ")), None)
    if due:
        assert deadlines.setdefault(scenario, due) == due, path
    elapsed, = [ast.literal_eval(s[8:])[2] for s in lines if s.startswith("AP tick ")]
    assert len(elapsed) == 24
    counters, = [ast.literal_eval(s.split("Counter(")[1][:-1]) for s in lines if s.startswith("AP counters ")]
    assert counters["rows"] == 9600
    if version == "new":
        active = mode == "4" or (scenario == "heavy" and mode == "auto")
        assert bool(counters.get("parallel_starts")) == active, path
        if active:
            assert all(counters.get("batch_" + k) for k in ("first", "plan", "second", "due")), path
    groups.setdefault(f"{version}-{scenario}-{mode}", []).append(dict(
        run=int(run), tick_ms=elapsed, counters=counters, digest=digest, deadlines=due))
assert groups
for group, runs in groups.items():
    samples = [v for r in runs for v in r["tick_ms"]]
    print(group, len(samples), round(median(samples), 3),
          "day", round(median(sum(r["tick_ms"]) for r in runs), 3))
Path(__file__).with_name("measurements024.json").write_text(json.dumps(groups, indent=2)+"\n", encoding="utf-8")
