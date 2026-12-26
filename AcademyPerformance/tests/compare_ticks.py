"""Compare Ren'Py tick_driver logs from alternating runs."""
from ast import literal_eval
from pathlib import Path
from statistics import median
import sys


def summarize(folder):
    digests = set()
    for build in ("legacy", "python"):
        days, ticks, captures, totals = [], [], [], []
        for run in range(1, 4):
            path = folder / f"{build}{run}.log"
            lines = path.read_text(encoding="utf-8").splitlines()
            assert "AP QA PASS" in lines and not any("AP QA FAIL" in s for s in lines)
            digest, = [s.split()[-1] for s in lines if s.startswith("AP digest ")]
            digests.add(digest)
            _, total, batch = next(literal_eval(s[8:]) for s in lines if s.startswith("AP tick "))
            assert len(batch) == 24 and abs(sum(batch) - total) < .001
            ticks.extend(batch)
            days.append(total)
            saves = [literal_eval(s[8:]) for s in lines if s.startswith("AP save ")]
            assert len(saves) == 3
            for capture, wall in saves:
                captures.append(capture)
                totals.append(wall)
        print(build, "median ms", dict(day=median(days), tick=median(ticks),
                                      capture=median(captures), save=median(totals)))
    assert len(digests) == 1
    print("Matching NPC and RNG states", digests.pop())


if __name__ == "__main__":
    summarize(Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parents[2] / "dist")
