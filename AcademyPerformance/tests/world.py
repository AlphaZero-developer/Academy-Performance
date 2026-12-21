"""Стенд запускает штатную генерацию 0.983 с параметрами редактора по умолчанию."""

import ctypes
import hashlib
import json
import os
import random
import sys
import threading
import time
from collections import Counter
from pathlib import Path

root = Path(__file__).parent
out = root / (os.environ["AP_WORLD_TAG"] + ".jsonl")
count = int(os.environ["AP_WORLD_COUNT"])
profile = os.getenv("AP_WORLD_PROFILE")
cycles = int(os.getenv("AP_WORLD_CYCLES", "2"))
slots = iter(filter(None, os.getenv("AP_WORLD_LOAD", "").split(",")))
seed = 123456
main = threading.get_ident()
samples = Counter()
phase = ""
stage = ""
iteration = 0
previous = {}
profiler = None


def log(event, **details):
	with out.open("a", encoding="utf8") as file:
		print(json.dumps(dict(event=event, **details)), file=file)


def sample():
	while True:
		time.sleep(0.005)
		if phase:
			frame = sys._current_frames()[main]
			stack = []
			while frame and len(stack) < 14:
				code = frame.f_code
				stack.append(f"{Path(code.co_filename).name}:{frame.f_lineno}/{code.co_name}")
				frame = frame.f_back
			samples[">".join(stack)] += 1


def rss():
	counters = (ctypes.c_size_t * 12)()
	ctypes.windll.psapi.GetProcessMemoryInfo(
		ctypes.c_void_p(-1), ctypes.byref(counters), ctypes.sizeof(counters)
	)
	return round(counters[2] / 1048576, 2), round(counters[1] / 1048576, 2)


def start(name):
	global phase, wall, cpu, profiler
	if profile == "calls":
		import _lsprof

		profiler = _lsprof.Profiler(subcalls=False)
		profiler.enable()
	samples.clear()
	log("start", name=name, rss=rss()[0])
	cpu = time.process_time()
	wall = time.perf_counter()
	phase = name


def finish():
	global phase
	elapsed = time.perf_counter() - wall
	used = time.process_time() - cpu
	name, phase = phase, ""
	memory, peak = rss()
	log(name, seconds=elapsed, cpu=used, rss=memory, peak=peak, cycle=iteration)
	if profiler:
		profiler.disable()
		rows = []
		for item in profiler.getstats():
			code = item.code
			label = (
				code
				if isinstance(code, str)
				else f"{Path(code.co_filename).name}:{code.co_firstlineno}/{code.co_name}"
			)
			rows.append((label, item.callcount, item.totaltime, item.inlinetime))
		with out.with_suffix(".calls").open("a") as file:
			print(json.dumps([name, rows]), file=file)
	elif profile == "1":
		with out.with_suffix(".samples").open("a") as file:
			print(json.dumps([name, samples]), file=file)


def reset_rng():
	api.random.reset()
	api.random.seed(seed)
	random.seed(seed)


def begin(renpy):
	global api, store, stage
	api = renpy
	store = api.store
	assert root.resolve() in Path(api.config.savedir).resolve().parents
	log(
		"hooks",
		rollback=sys.modules["renpy.rollback"].reached.__module__,
		graph=store.academy_npc_persistence._snapshot_graph.__module__,
		progress=store.academy_npc_generation.progress.__module__,
	)
	log(
		"begin",
		count=count,
		active=bool(getattr(store._rnpc_routine_tick_changed_steps, "_ap_installed", False)),
	)
	if profile == "1":
		threading.Thread(target=sample, daemon=True).start()
	# load передаёт управление метке загрузки и не возвращается. Для сравнения
	# двух холодных запусков устанавливаем общий seed до первого load.
	if os.getenv("AP_WORLD_SEED_LOAD") == "1":
		reset_rng()
		log("before_load", rng=rng_digest())
	load_next()
	reset_rng()
	stage = "start"
	api.jump("start")


def statement(name):
	global stage
	if not stage:
		return
	filename, line = api.get_filename_line()
	if stage == "start" and filename.endswith("new.rpy") and line == 1352:
		stage = "editor"
		log("editor")
		api.jump("after_editor_main_character")
	if stage == "editor" and filename.endswith("editor_main_character.rpy") and line == 372:
		store.number_npc_max = count
		reset_rng()
		stage = "generating"
		start("generate")
		api.jump("_random_npc")
	if stage == "generating" and filename.endswith("generator_randomized_npc.rpy"):
		if line == 5011:
			log("population", elapsed=time.perf_counter() - wall)
		if line == 5149:
			finish()
			stage = ""
			api.jump("ap_bench_world")


def rng_digest():
	return hashlib.sha256(
		repr((api.random.getstate(), api.random.stack, random.getstate())).encode()
	).hexdigest()


def digest(event="digest"):
	global previous
	records = list(store._npc_store_items())
	current = {}
	state = hashlib.sha256()
	for actor, npc in sorted(records):
		state.update(actor.encode())
		raw = repr(npc).encode()
		state.update(raw)
		if profile:
			current[actor] = {key: hash(repr(value)) for key, value in npc.items()}
	if profile and previous:
		changed = Counter()
		for actor, fields in current.items():
			old = previous.get(actor, {})
			for key in fields.keys() | old.keys():
				if fields.get(key) != old.get(key):
					changed[key] += 1
		log("changes", keys=changed.most_common(24))
	previous = current
	rng = rng_digest()
	log(
		event,
		cycle=iteration,
		records=len(records),
		maximum=store.number_npc_max,
		sha=state.hexdigest(),
		rng=rng,
	)
	return state.hexdigest(), rng


def mutate():
	actor, npc = next(
		(name, record)
		for name, record in store._npc_store_items()
		if name != "npc999" and "gender_npc" in record
	)
	npc["ap_world_probe"] = api.random.randint(1, 1000000)
	npc["appearance"]["ap_world_probe"] = actor
	return digest("probe")


def probe():
	global before, after
	before = digest("probe")
	after = mutate()
	assert before != after


def replay():
	restored = digest("probe")
	repeated = mutate()
	log("rollback", restored=restored[0] == before[0], replay=repeated == after)
	log("complete")
	api.quit()


def initial_tick():
	if "ap_npc" in sys.modules:
		log("templates", count=sys.modules["ap_npc"].stats["biography_templates"])
	digest()
	start("schedule")
	with store.academy_time_runtime.normalized_clock(store):
		store.rnpc_routine_tick()
	finish()
	digest()

	if os.getenv("AP_WORLD_DIALOGUE") == "1":
		_start_dialogue()


def _start_dialogue():
	import importlib.util

	for name in ("ui_latency", "ui_dialogue"):
		spec = importlib.util.spec_from_file_location(name, root / (name + ".py"))
		driver = importlib.util.module_from_spec(spec)
		sys.modules[name] = driver
		spec.loader.exec_module(driver)
	sys.modules["ui_dialogue"].generated(api)


def load(slot):
	log("slot", name=slot)
	start("load")
	api.load(slot)


def load_next():
	slot = next(slots, None)
	if slot:
		load(slot)


def round_trip():
	global iteration
	load_next()
	if iteration >= cycles:
		if cycles >= 3:
			api.jump("ap_bench_rollback")
		log("complete")
		api.quit()
	iteration += 1
	auto = iteration == 3
	slot = "auto-npc" if auto else f"ap-world-{count}-{iteration}"
	digest()
	start("auto" if auto else "save")
	api.save(slot)
	if auto:
		store.academy_npc_persistence.flush_autosave(api, force=True)
	store.academy_npc_persistence.flush_saves()
	finish()
	if "ap_npc" in sys.modules:
		log("archives", count=sys.modules["ap_npc"].stats["compressed_logs"])
	paths = list((root / "game/saves").glob(slot + "-*.save"))
	log("bytes", size=paths[0].stat().st_size if paths else 0)
	load(slot)


def loaded():
	finish()
	digest()
	if os.getenv("AP_WORLD_ROLLBACK"):
		api.jump("ap_bench_rollback")
	api.jump("ap_bench_loaded")
