"""Сравнение RNG, порядка ключей и связей между объектами на каждом yield."""

from pathlib import Path
import sys

sys.argv[1:] = ["40", "2", "fixture"]
fixture = Path(__file__).with_name("tick.py")
exec(compile(fixture.read_text(encoding="utf-8"), str(fixture), "exec"))


def trace(implementation):
	global _rnpc_routine_tick_changed_steps
	_rnpc_routine_tick_changed_steps = implementation
	reset()
	persistent.maximum_RNPCs_in_location = 2
	store.npc_in_location = []
	npc17["work_of_RNPCs"] = D(start_work=22, end_work=5, location_for_work=("gym", "park", "cafe"))
	for t in (0, 60, 480, 600, 1320, 1500, 12120):
		clockset(t)
		task = rnpc_routine_tick_steps()
		while True:
			try:
				value = next(task)
			except StopIteration as stop:
				yield t, "end", stop.value
				break
			links = [
				(actor, rt._decisions.get(actor) is npc.get("_routine_state", {}).get("applied"))
				for actor, npc in rt._actors.items()
			]
			payload = json.dumps(
				(state(), links, {k: sorted(v) for k, v in rt._locations.items()})
			).encode()
			yield t, value, hashlib.sha256(payload).digest()


expected = list(trace(base))
actual = list(trace(native))
assert len(expected) == len(actual)
for index, (left, right) in enumerate(zip(expected, actual)):
	assert left == right, (index, left, right)
print(ap.stats)
assert (
	ap.stats["ordered"]
	and ap.stats["repeat_reused"]
	and ap.stats["decision"]
	and not ap.stats["errors"]
)
print("PASS", len(actual) - 7, "suspensions, 7 returns")
