"""Run using bundled Python 3.12 from School root. Each pool has its own process."""
from pathlib import Path
import subprocess
import sys
import os

here = Path(__file__).resolve().parent
if len(sys.argv) == 1:
    for workers in (1, 2, 4, 6, 8, 12):
        subprocess.run([sys.executable, "-B", "-S", "-X", "utf8", __file__,
                        "128", str(workers), "fixture"], check=True)
    sys.exit()

fixture = here / "tick.py"
exec(compile(fixture.read_text(encoding="utf-8"), str(fixture), "exec"))
def fingerprint(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=True,
                                     separators=(",",":")).encode()).hexdigest()

def verify():
    global _rnpc_routine_tick_changed_steps
    _rnpc_routine_tick_changed_steps = base
    expected = [fingerprint(snap) for snap in events()]
    _rnpc_routine_tick_changed_steps = native
    for target, result in zip(expected, events(), strict=True):
        assert fingerprint(result) == target, (threads, result[0])
    assert ap.stats["decision"] > N and not ap.stats["errors"]
    # Abandoned generators must not leave redirected functions or actor data behind.
    reset()
    clockset(120)
    saved = (ar.advance, ar.decision, ar.next_update)
    pending = rnpc_routine_tick_steps()
    next(pending)
    assert saved == (ar.advance, ar.decision, ar.next_update)
    pending.close()
    assert not rt._suspend and not getattr(ap._local, "active", None)
    tick(180)
    assert saved == (ar.advance, ar.decision, ar.next_update)
    print("PASS", threads, "threads", len(expected), "steps", N, "NPC",
          "cancel/restart OK", dict(ap.stats), flush=True)
verify()

