"""Сравнение выбора NPC и генераторов случайных чисел на копии сохранения."""

import hashlib
import os
import random
import time
import traceback
from pathlib import Path

path = Path(__file__).with_name("event-result.txt")
baseline = []
SEED = 123456


def log(*args):
	with path.open("a", encoding="utf8") as file:
		print(*args, file=file)


def run(api):
	store = api.store
	is_baseline = not baseline
	try:
		select_actor = store.someone_from_rnpcs
		if os.environ.get("AP_QA_HOT") == "1":
			from academy_online.mods import catalog

			assert os.path.samefile(api.config.basedir, os.environ["AP_QA_ROOT"])
			name = "academy_performance_mod"
			if (store.get_mod_state(name) == "enabled") == is_baseline:
				catalog.ui_action(store.toggle_mod, name)
			assert select_actor._ap_events != is_baseline
		else:
			assert select_actor._ap_events
			if is_baseline:
				select_actor = select_actor.__wrapped__
		api.random.reset()
		api.random.seed(SEED)
		random.seed(SEED)
		store.location_gg = "park"
		total = 0
		results = []
		conditions = [
			row["condition"] + " and not npc_id in events_was_in_use_for_rnpcs"
			for row in store.dict_with_sorted_events_for_game_variable.values()
		]
		conditions.append("custom_eval(npc_id).get('pregnancy_event', 0) == 1")
		for condition in conditions:
			start = time.perf_counter()
			result = select_actor(condition)
			total += time.perf_counter() - start
			state = (api.random.getstate(), getattr(api.random, "stack", []), random.getstate())
			results.append((result, hashlib.sha256(repr(state).encode()).hexdigest()))
		log("original" if is_baseline else "mod", len(results), total, len(set(results)))
		if is_baseline:
			baseline.extend(results)
		else:
			assert baseline == results, [
				i for i, pair in enumerate(zip(baseline, results)) if pair[0] != pair[1]
			]
			log("equal")
	except Exception:
		log(traceback.format_exc())
		api.quit()
	# Перезагрузка убирает побочные эффекты условий между двумя прогонами.
	if is_baseline:
		api.load("qa-current")
	api.quit()
