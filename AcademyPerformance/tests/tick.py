"""Проверка расписания на коде Academy Life 0.983 без запуска рендера.

Запуск из каталога игры: python tick.py <число NPC> <число потоков> <режим>.
Ноль потоков оставляет Python. Режим fixture загружает только окружение теста.
"""

import collections
import copy
import ctypes as ct
import gc
import hashlib
import io
import json
import math
import os
import pickle
import random
import subprocess
import sys
import time
import zlib
from collections.abc import Mapping, Sequence
from types import SimpleNamespace as NS

# Формат индекса и диапазоны строк относятся к архиву версии 0.983.
ARCHIVE_MASK = 0x42424242


class ArchiveIndex(pickle.Unpickler):
	def find_class(self, *args):
		raise ValueError("unexpected class in archive index")


archive = open("game/archive.rpa", "rb")
index_offset = int(archive.readline().split()[1], 16)
archive.seek(index_offset)
index = ArchiveIndex(io.BytesIO(zlib.decompress(archive.read()))).load()


def read(name):
	offset, size, prefix = index[name][0]
	archive.seek(offset ^ ARCHIVE_MASK)
	return prefix + archive.read((size ^ ARCHIVE_MASK) - len(prefix))


import textwrap


def part(module, *ranges):
	"""Извлекает полные функции. Строки нумеруются с единицы, обе границы включены."""
	lines = read("system/" + module + ".rpy").decode("utf8").splitlines()
	blocks = (textwrap.dedent("\n".join(lines[start - 1 : end])) for start, end in ranges)
	return "\n".join(blocks) + "\n"


src = (
	part("module_moving_to_location", (15, 17), (33, 35), (136, 341), (352, 544))
	+ part("activity_RNPCs_new", (18, 64), (68, 79), (102, 108), (173, 178), (302, 455))
	+ part("NPC_system", (100, 120))
)
del index
archive.close()

# Исполняемые функции игры разрешают имена в этом же модуле, как в renpy.store.
sys.path.insert(0, "game/python-packages")
import academy_time_runtime
import academy_distribution_runtime as rt
import academy_npc_routines as ar
import rnpc_refusal_logic

academy_distribution_runtime = rt


class Record(dict):
	"""Игра различает точный тип dict и его подклассы."""


# Сокращение используется также отдельными сценариями, загружающими fixture.
D = Record
NPC_COUNT = int(sys.argv[1])
N = NPC_COUNT  # Имя из старых сценариев сравнения.
SEED = 42
DAY_MINUTES = 24 * 60
BENCHMARK_END = 8 * DAY_MINUTES + 10 * 60
SKIPS = (60, DAY_MINUTES, 7 * DAY_MINUTES)

store = sys.modules["__main__"]
renpy = NS(random=random.Random(SEED))
rt._store = store
rt._api = NS(game=NS(after_rollback=False))
persistent = NS(
	no_activity=False,
	maximum_RNPCs_in_location=20,
	interval_calculations=0,
	generate_chubby=True,
	milfs_in_the_game=True,
)
quest_giver_list = list_for_doesnt_show_RNPCs = ()
what_are_doing = Record()
location_gg = "school_class1"
is_rain = False
location_dict = {}
number_npc_max = NPC_COUNT
procent_npc_generate = 100


def normalize_npc_record(record):
	return record


def all_npc_list(is_eval=True):
	return {actor_id: globals()["npc" + str(actor_id)] for actor_id in range(1, NPC_COUNT + 1)}


def clockset(game_time):
	global hour, minute, days, weeks, month, years
	calendar = ar.calendar(game_time)
	hour, minute, days, weeks, month, years = [
		calendar[field] for field in ("hour", "minute", "day", "week", "month", "year")
	]


def ram():
	# В PROCESS_MEMORY_COUNTERS на x64 первые два DWORD занимают один size_t.
	current, peak = 2, 1
	bytes_per_mib = 1024**2
	counters = (ct.c_size_t * 12)()
	ct.windll.psapi.GetProcessMemoryInfo(
		ct.c_void_p(-1), ct.byref(counters), ct.sizeof(counters)
	) or sys.exit("ram error")
	return [round(counters[i] / bytes_per_mib, 2) for i in (current, peak)]


academy_npc_routines = ar


def _npc_needs_restore(x):
	return False


exec(src)
folder = os.path.abspath("game/modifications/academy_performance_mod")
sys.path.insert(0, folder)
import ap_npc as ap

base = _rnpc_routine_tick_changed_steps
threads = int(sys.argv[2])
if threads:
	assert ap.install(store, folder, threads, log=lambda x: print(x, file=sys.stderr))
native = _rnpc_routine_tick_changed_steps


def reset():
	"""Воспроизводимые анкеты. Множители распределяют признаки без вызовов RNG."""
	global is_rain, what_are_doing, location_dict, RNPC_for_cohabitation
	rt.reset()
	renpy.random.seed(SEED)
	location_dict = {}
	what_are_doing = Record()
	is_rain = False
	RNPC_for_cohabitation = {}
	for actor_id in range(1, NPC_COUNT + 1):
		globals()["npc" + str(actor_id)] = Record(
			id_npc=actor_id,
			activity=0,
			location_npc="apartament",
			school_class_npc=actor_id % 3 + 1,
			gender_npc=1 + actor_id % 2,
			school_absenteeism=actor_id * 17 % 41,
			night_walk=actor_id * 13 % 51,
			bravery=actor_id % 100,
			appearance=Record(depravity=actor_id * 7 % 101),
			is_this_teacher=actor_id % 20 == 0,
			romantic_partner=0,
			npc_activity=0,
		)


def state():
	"""Порядок полей входит в контрольную сумму сценария."""
	return (
		rt._actors,
		rt._due,
		rt._decisions,
		rt._actor_locations,
		location_dict,
		getattr(store, "npc_in_location", []),
		renpy.random.getstate(),
	)


def tick(game_time):
	clockset(game_time)
	return rnpc_routine_tick()


def diff(expected, actual, path=""):
	if expected == actual:
		return
	if isinstance(expected, dict) and isinstance(actual, dict):
		for key in expected.keys() | actual.keys():
			diff(
				expected.get(key, "<missing>"), actual.get(key, "<missing>"), path + "/" + str(key)
			)
	elif isinstance(expected, (list, tuple)) and isinstance(actual, (list, tuple)):
		for key, (left, right) in enumerate(zip(expected, actual)):
			diff(left, right, path + "/" + str(key))
	raise AssertionError((path, repr(expected)[:350], repr(actual)[:350]))


# В конце время идёт назад. Сортировка убрала бы проверку отката.
# fmt: off
EVENT_MINUTES = (
	0, 1, 2, 15, 59, 60, 61,  # первый час
	360, 479, 480, 500, 531, 599, 600, 655,  # подъём и начало занятий
	721, 780, 795, 810, 840, 965, 1050, 1100,  # обед и кружки
	1320, 1439, 1440, 1570, 2970,  # переход через полночь
	12120, 12200, 13000, 13001, 25000, 35222,  # длинные пропуски
	2400, 2460,  # возврат и интервальный режим
)
# fmt: on
WEATHER_CHANGES = (480, 780, 1050, 1439)


def configure_scenario():
	"""Распределяем признаки независимо, чтобы у персонажей встречались их сочетания."""
	global RNPC_for_cohabitation
	for actor_id in range(1, NPC_COUNT + 1):
		npc = globals()["npc" + str(actor_id)]
		npc.update(night_walk=actor_id * 19 % 101, school_absenteeism=actor_id * 13 % 101)
		if actor_id % 7 == 0:
			npc["character_trait"] = "Агрессивный"
		if actor_id % 11 == 0:
			npc["is_this_milf"] = True
			npc["work_of_RNPCs"] = "medical"
		if actor_id % 17 == 0:
			npc["work_of_RNPCs"] = Record(start_work=22, end_work=5, location_for_work=("gym",))
		if actor_id % 23 == 0:
			npc["event_locked"] = True
		# Соседи с индексами 2 и 3 образуют взаимную пару.
		if actor_id % 8 in (2, 3):
			npc["romantic_partner"] = "npc" + str(actor_id ^ 1)
		if actor_id % 13 == 0:
			npc["permanently_in_home"] = True
		if actor_id % 5 == 1:
			npc["club_npc_name"] = "Клуб плавания"
		if actor_id % 19 == 0:
			what_are_doing["npc" + str(actor_id)] = Record(
				date=(0, 1, 1, 2), location={10: "park"}, activity={10: 21}
			)
	RNPC_for_cohabitation = {"id": 1, "state": True}


def events():
	global is_rain
	reset()
	configure_scenario()
	for game_time in EVENT_MINUTES:
		if game_time in WEATHER_CHANGES:
			is_rain = not is_rain
		if game_time == 599:
			npc1["common_cold"] = True
			rt.invalidate("npc1")
		if game_time == 600:
			npc2["_routine_state"]["awake_until"] = 700
			rt.invalidate("npc2")
		if game_time == DAY_MINUTES:
			rt.reset()
		if game_time == 2460:
			persistent.interval_calculations = 1
		yield game_time, tick(game_time), copy.deepcopy(state())
	persistent.interval_calculations = 0


# В режиме fixture управление возвращается вызывающему тесту.
if sys.argv[3] == "test":
	_rnpc_routine_tick_changed_steps = base
	reference_states = list(events())
	_rnpc_routine_tick_changed_steps = native
	for expected, actual in zip(reference_states, events(), strict=True):
		diff(expected, actual, str(actual[0]))
	print("OK", len(reference_states), ap.stats)
	assert ap.stats["advance"] > N and not ap.stats["errors"] and not ap.stats["fallback"]

elif sys.argv[3] == "bench":
	# Сравниваем целый тик. Подготовка мира и хеширование не входят в замер.
	for delta in SKIPS:
		reset()
		now = BENCHMARK_END
		_rnpc_routine_tick_changed_steps = base
		tick(now - delta)
		_rnpc_routine_tick_changed_steps = native
		clockset(now)
		gc.collect()
		memory_before = ram()
		stats = ap.stats.copy()
		started = time.perf_counter()
		cpu_time = time.process_time()
		rnpc_routine_tick()
		elapsed = time.perf_counter() - started
		cpu_time = time.process_time() - cpu_time
		rss, peak = ram()
		used = ap.stats - stats
		assert not threads or used["decision"] == N and used["next_update"] == N, used
		assert all(n["_routine_state"]["updated_at"] == now for n in rt._actors.values())
		digest = hashlib.sha256(
			json.dumps(state(), sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
		).hexdigest()
		print(
			N,
			threads,
			delta,
			round(elapsed * 1000, 3),
			round(cpu_time * 1000, 3),
			memory_before[0],
			rss,
			peak,
			digest,
			used["decision"],
			flush=True,
		)
elif sys.argv[3] == "types":

	def exact(expected, actual, path):
		if isinstance(expected, dict) and isinstance(actual, dict):
			if list(expected) != list(actual):
				print("order", path, list(expected)[:10], list(actual)[:10])
				return
			for key in expected:
				exact(expected[key], actual[key], path + "/" + str(key))
		elif isinstance(expected, (list, tuple)) and isinstance(actual, (list, tuple)):
			for index, (left, right) in enumerate(zip(expected, actual)):
				exact(left, right, path + "/" + str(index))
		elif type(expected) != type(actual) or expected != actual:
			print(path, repr(expected), repr(actual))

	for delta in SKIPS:
		for mode in (base, native):
			reset()
			_rnpc_routine_tick_changed_steps = base
			tick(BENCHMARK_END - delta)
			_rnpc_routine_tick_changed_steps = mode
			tick(BENCHMARK_END)
			if mode == base:
				reference = copy.deepcopy(state())
			else:
				diff(reference, state(), str(delta))
				exact(reference, state(), str(delta))
