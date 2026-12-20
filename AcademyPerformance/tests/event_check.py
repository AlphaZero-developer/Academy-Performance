"""Сравнение выбора NPC и генераторов случайных чисел на копии сохранения."""

import hashlib
import random
import time
import traceback
from pathlib import Path

path = Path(__file__).with_name("event-result.txt")
baseline = []


def log(*args):
	with path.open("a", encoding="utf8") as file:
		print(*args, file=file)


def run(api):
	s = api.store
	first = not baseline
	try:
		fn = s.someone_from_rnpcs
		assert fn._ap_events
		if first:
			fn = fn.__wrapped__
		api.random.reset()
		api.random.seed(123456)
		random.seed(123456)
		s.location_gg = "park"
		total = 0
		rows = []
		for row in s.dict_with_sorted_events_for_game_variable.values():
			expr = row["condition"] + " and not npc_id in events_was_in_use_for_rnpcs"
			start = time.perf_counter()
			result = fn(expr)
			total += time.perf_counter() - start
			state = (api.random.getstate(), getattr(api.random, "stack", []), random.getstate())
			rows.append((result, hashlib.sha256(repr(state).encode()).hexdigest()))
		log("original" if first else "mod", len(rows), total, len(set(rows)))
		if first:
			baseline.extend(rows)
		else:
			assert baseline == rows, [
				i for i, pair in enumerate(zip(baseline, rows)) if pair[0] != pair[1]
			]
			log("equal")
	except Exception:
		log(traceback.format_exc())
		api.quit()
	if first:
		api.load("qa-current")
	api.quit()
