"""Для каждого размера пула запускаем новый процесс встроенного Python 3.12."""

import os
import subprocess
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
if len(sys.argv) == 1:
	for workers in (1, 2, 4, 6, 8, 12):
		subprocess.run(
			[sys.executable, "-B", "-S", "-X", "utf8", __file__, "128", str(workers), "fixture"],
			check=True,
		)
	sys.exit()

fixture = here / "tick.py"
exec(compile(fixture.read_text(encoding="utf-8"), str(fixture), "exec"))


def verify_shifts():
	from ap_npc.bridge.resident import _regular_shift, _shift

	classes = NS(RevertableDict=dict, RevertableList=list)
	job = {
		"start_work": 22,
		"end_work": 7,
		"location_for_work": ["park", "cafe", "park"],
		"what_is_activity": [False, 1, [2], None, 3, 1],
	}
	for start in (0, 8, 22, 23):
		for end in (0, 7, 23, 24):
			for actions in (job["what_is_activity"], [], [True, "1"]):
				shift = dict(job, start_work=start, end_work=end, what_is_activity=actions)
				expected = ar._work_spec({"work_of_RNPCs": shift}, {})
				actual = _regular_shift(shift, classes)
				assert actual == expected and list(actual) == list(expected)
				assert all(type(value) is int for value in actual["activities"])

	for key, value in (
		("start_work", -1), ("start_work", 24), ("start_work", True),
		("end_work", 25), ("end_work", 7.5), ("location_for_work", []),
		("location_for_work", ["", "park"]), ("what_is_activity", None),
		("school_days", True), ("break_minutes", 10),
	):
		shift = {**job, key: value}
		assert _regular_shift(shift, classes) is None
		npc = {"work_of_RNPCs": shift}
		assert _shift(ar, npc, shift, "room") == ar._work_spec(npc, {"school_location": "room"})


def fingerprint(obj):
	return hashlib.sha256(
		json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode()
	).hexdigest()


def verify():
	global _rnpc_routine_tick_changed_steps
	_rnpc_routine_tick_changed_steps = base
	expected = [fingerprint(snap) for snap in events()]
	_rnpc_routine_tick_changed_steps = native
	for target, result in zip(expected, events(), strict=True):
		assert fingerprint(result) == target, (threads, result[0])
	assert ap.stats["decision"] > N and not ap.stats["errors"]
	# После отмены генератора следующий тик должен начаться без ссылок на прошлый пакет.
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
	print(
		"PASS",
		threads,
		"threads",
		len(expected),
		"steps",
		N,
		"NPC",
		"cancel/restart OK",
		dict(ap.stats),
		flush=True,
	)


verify_shifts()
verify()
