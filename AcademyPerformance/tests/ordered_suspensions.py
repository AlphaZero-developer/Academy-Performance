"""Сравнение RNG, порядка ключей и связей между объектами на каждом yield."""

import sys
from pathlib import Path

sys.argv[1:] = ["40", "0", "fixture"]
fixture = Path(__file__).with_name("tick.py")
exec(compile(fixture.read_text(encoding="utf-8"), str(fixture), "exec"))

from ap_npc.live import Switch


# Смена пересекает полночь. Последний шаг пропускает несколько суток.
CHECKPOINTS = (0, 60, 480, 600, 1320, 1500, 12120)


def trace(implementation, toggle=False):
	global _rnpc_routine_tick_changed_steps
	_rnpc_routine_tick_changed_steps = implementation
	reset()
	persistent.maximum_RNPCs_in_location = 2
	store.npc_in_location = []
	npc17["work_of_RNPCs"] = Record(
		start_work=22, end_work=5, location_for_work=("gym", "park", "cafe")
	)
	for game_time in CHECKPOINTS:
		clockset(game_time)
		if toggle:
			assert switch.apply(True)
		steps = rnpc_routine_tick_steps()
		index = 0
		while True:
			try:
				value = next(steps)
			except StopIteration as stop:
				yield game_time, "end", stop.value
				break
			if toggle:
				assert getattr(ap._local, "active", None) is None
				index += 1
				if index in (1, 21, 33):
					switch.apply(index == 21)
			links = [
				(actor, rt._decisions.get(actor) is npc.get("_routine_state", {}).get("applied"))
				for actor, npc in rt._actors.items()
			]
			payload = json.dumps(
				(
					state(),
					links,
					{location: sorted(actors) for location, actors in rt._locations.items()},
				)
			).encode()
			yield game_time, value, hashlib.sha256(payload).digest()


expected = list(trace(base))
switch = Switch(store, folder, lambda message: None, threads=2)
assert switch.apply(True)
switch.register()
native = store._rnpc_routine_tick_changed_steps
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
print("PASS", len(actual) - len(CHECKPOINTS), "suspensions,", len(CHECKPOINTS), "returns")
for index, (left, right) in enumerate(zip(expected, trace(native, toggle=True), strict=True)):
	assert left == right, index
assert not switch.apply(False)
assert native.target is base
assert not rt._suspend and not getattr(ap._local, "active", None)
print("PASS switching inside suspended ticks")

reset()
clockset(0)
assert switch.apply(True)
pending = rnpc_routine_tick_steps()
next(pending)
assert not switch.apply(False)
pending.close()
assert not rt._suspend and not getattr(ap._local, "active", None)
decisions = ap.stats["decision"]
tick(60)
assert ap.stats["decision"] == decisions
assert switch.apply(True)
tick(120)
assert ap.stats["decision"] > decisions
print("PASS cancel on disable, original and accelerated tick")
