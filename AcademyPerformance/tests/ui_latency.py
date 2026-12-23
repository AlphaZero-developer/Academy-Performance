"""Ввод SDL и кадры School.exe. Запуск только в изолированной копии с ui_latency.rpy.txt."""

import copy
import hashlib
import io
import json
import random
import os
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).parent
CLOCK = time.perf_counter
PHONE = ("contact_of_mc", "bank_app_of_phone", "profile_new", "menu_of_accurance", "music")
MENU = ("save", "load", "preferences", "history")
WORLD = (
	"maps", "backpack_new", "diary", "events_screen", "waste_time_interface",
	"daily_schedule_interface", "upgrade_room", "open_calendar", "close_phone",
)
SCREENS = (*WORLD, *PHONE, *MENU, "menu_equip_for_mc")
FIELDS = ("open_calendar", "close_phone", "open_additional_menu", "menu_npc_z_e1")
TABS = ("sublocation_in_interface_", "favorite_in_interface_", "rnpcs_in_interface_")
JUMPS = {"alarm": "alarm_screen", "sleep": "sleep_interface", "computer": "computer"}
ROUTE = os.getenv("UI_ROUTE", "main")
if ROUTE == "room":
	SCREENS = (*TABS, "open_additional_menu", "food_new", "alarm_screen", "sleep_interface")
elif ROUTE in ("computer", "desktop"):
	SCREENS = ("computer",)
elif ROUTE == "details":
	SCREENS = ("close_phone", *PHONE, *MENU)
elif ROUTE == "park":
	SCREENS = ("search_npc_interface", "choice_character", "rnpcs_in_interface_")


def populate(api):
	"""Создаёт тестовые записи из шаблонов слота и сверяет индекс после штатного тика."""
	count = int(os.environ.get("AP_QA_NPCS", "400"))
	if count not in (120, 200, 300, 400) and not (count == 5000 and ROUTE == "schedule"):
		raise ValueError("Unsupported test population")
	store = api.store
	api.random.reset()
	api.random.seed(123456)
	runtime = store.academy_distribution_runtime
	templates = [npc for _, npc in runtime.actors() if type(npc.get("id_npc")) is int]
	for number in range(1, count + 1):
		record = copy.deepcopy(templates[(number - 1) % len(templates)])
		record.pop("_routine_state", None)
		record.update(id_npc=number, romantic_partner=0, npc_activity=0)
		setattr(store, "npc" + str(number), record)
	store.number_npc_max = count
	store.procent_npc_generate = 100
	store.list_for_doesnt_show_RNPCs = store.list(store.quest_giver_list)
	runtime.reset()
	store.rnpc_routine_tick()
	assert len(runtime.actors()) == count


def actions(action):
	"""Возвращает только цели открытия, без текста кнопок и содержимого слота."""
	if isinstance(action, (list, tuple)):
		for child in action:
			yield from actions(child)
	elif type(action).__name__ in ("Show", "ShowMenu"):
		yield action.screen
	elif type(action).__name__ == "Jump" and action.label in JUMPS:
		yield JUMPS[action.label]
	elif type(action).__name__ == "SetVariable":
		if action.field in FIELDS and action.value:
			yield action.field
		elif action.field == "in_interface_" and action.value in TABS:
			yield action.value
	else:
		function = getattr(action, "callable", None)
		if getattr(function, "__name__", "") == "academy_open_character_profile":
			yield "menu_equip_for_mc"


def position(api, name):
	"""Находит центр активной кнопки в физических координатах окна."""
	for focus in api.display.focus.focus_list:
		if focus.x is None or name not in actions(getattr(focus.widget, "action", None)):
			continue
		x = focus.x + focus.w / 2
		y = focus.y + focus.h / 2
		return tuple(map(int, api.display.draw.untranslate_point(x, y)))
	raise RuntimeError("Missing button " + name)


def _digest(api, surface):
	with io.BytesIO() as data:
		api.display.module.save_png(surface, data, 0)
		return hashlib.sha256(data.getbuffer()).hexdigest()


def _tiles(api, surface):
	# Сравниваем участки движущихся экранов без записи самих снимков.
	width, height = surface.get_size()
	for y in range(0, height, 40):
		for x in range(0, width, 40):
			rect = (x, y, min(40, width - x), min(40, height - y))
			yield _digest(api, surface.subsurface(rect))[:16]


def observe(owner, name, callback):
	"""Подключает таймер после штатного вызова на время тестового процесса."""
	original = getattr(owner, name)

	def wrapper(*args, **kwargs):
		start = CLOCK()
		result = original(*args, **kwargs)
		callback(start, CLOCK(), result, *args)
		return result

	setattr(owner, name, wrapper)


def select_mode(api, enabled):
	"""Переключает только тестовый мод и проверяет фактическую активацию."""
	from academy_online.mods import catalog

	store = api.store
	name = "academy_performance_mod"
	if (store.get_mod_state(name) == "enabled") != enabled:
		catalog.ui_action(store.toggle_mod, name)
	assert store._rnpc_routine_tick_changed_steps._ap_installed == enabled
	assert store.someone_from_rnpcs._ap_events == enabled


class Probe:
	"""Сопоставляет нажатие с рендером цели и концом перехода Ren’Py."""

	def __init__(self, api):
		self.api = api
		self.p = api.display.core.pygame
		self.output = ROOT / (Path(os.environ["UI_TAG"]).name + ".jsonl")
		if self.output.exists():
			raise FileExistsError(self.output)
		self.profile = None
		self.row = None
		self.frames = []
		self.round = 0
		self.steps = iter(SCREENS)
		self.deadline = CLOCK() + 1
		self.ready = False
		self.active = False
		self.previous = None
		self.rebuilds = Counter()
		observe(api.display.core.Interface, "draw_screen", self.frame)
		for name in ("event_poll", "event_wait"):
			observe(api.display.core.Interface, name, self.event)
		observe(api.display.screen.ScreenDisplayable, "update", self.update)
		observe(api.display.screen.ScreenDisplayable, "render", self.render)
		observe(api.display.predict, "displayable", self.predict)
		api.config.periodic_callbacks.append(self.tick)

	def write(self, data):
		with self.output.open("a", encoding="utf8") as stream:
			print(json.dumps(data), file=stream)

	def predict(self, start, end, result, *args):
		if self.row and "first" not in self.row:
			self.row["predict"] += (end - start) * 1000

	def event(self, start, end, event, interface):
		expected = self.p.KEYDOWN if ROUTE == "desktop" else self.p.MOUSEBUTTONDOWN
		if self.row and event.type == expected:
			self.row.setdefault("queue", (end - self.sent) * 1000)

	def update(self, start, end, result, screen, *args):
		if self.row and result is not None:
			self.rebuilds[screen.screen_name[0]] += 1
			self.row["update"] += (end - start) * 1000

	def render(self, start, end, result, screen, *args):
		if self.row and "queue" in self.row:
			name = self.row["name"]
			if name in FIELDS or name in TABS:
				if screen.screen_name[0] in ("room", "park"):
					if name in TABS:
						self.ready |= self.api.store.in_interface_ == name
					else:
						self.ready |= bool(getattr(self.api.store, name))
			elif screen.screen_name[0] == name:
				self.ready = True

	def frame(self, start, end, result, interface, root, fullscreen, draw):
		if not draw:
			return
		previous = self.previous
		self.previous = end
		if self.row:
			if previous:
				self.frames.append(((end - previous) * 1000, (end - start) * 1000))
			if self.ready and "done" not in self.row:
				elapsed = (end - self.sent) * 1000
				self.row.setdefault("built", elapsed)
				if interface.get_ongoing_transition() and not interface.transition_time.get(None):
					return
				self.row.setdefault("first", elapsed)
				self.row.setdefault("sl", self.row["update"])
				if not interface.get_ongoing_transition():
					self.row["done"] = elapsed
					self.deadline = end + .06

	def reset(self, name):
		if name in TABS:
			self.api.store.in_interface_ = "actions_in_interface_"
			self.api.restart_interaction()
			return
		if name in JUMPS.values() and ROUTE != "desktop":
			self.api.jump("home")
		if name == "choice_character":
			self.api.hide_screen("search_npc_interface")
		if name == "food_new":
			self.api.store.open_additional_menu = False
		if name in MENU[:-1] or name in ("close_phone", "open_additional_menu", "search_npc_interface"):
			return
		if name in ("history", "menu_equip_for_mc"):
			for kind in self.p.KEYDOWN, self.p.KEYUP:
				event = self.p.event.Event(
					kind, key=self.p.K_ESCAPE, mod=0, unicode="", scancode=41, repeat=False,
				)
				self.p.event.post(event)
			return
		if name not in FIELDS:
			self.api.hide_screen(name)
		if name in FIELDS or name == PHONE[-1]:
			self.api.store.close_phone = False
			self.api.store.open_calendar = False
		self.api.restart_interaction()

	def _input(self, name):
		if ROUTE == "desktop":
			return [
				self.p.event.Event(
					kind, key=self.p.K_F6, mod=0, unicode="", scancode=63, repeat=False,
				)
				for kind in (self.p.KEYDOWN, self.p.KEYUP)
			]

		pos = position(self.api, name)
		return [
			self.p.event.Event(kind, button=1, pos=pos, touch=False, which=0, clicks=1)
			for kind in (self.p.MOUSEBUTTONDOWN, self.p.MOUSEBUTTONUP)
		]

	def click(self, name):
		events = self._input(name)
		active = bool(getattr(self.api.store.someone_from_rnpcs, "_ap_events", False))
		if os.getenv("UI_CHECK"):
			import academy_ui_lists
			predict = self.api.display.im.Image.predict_one
			assert bool(getattr(predict, "_ap_sprites", False)) == active
			assert hasattr(academy_ui_lists.mc_stats_key, "__wrapped__") == active
		self.row = dict(name=name, trial=self.round, active=active, update=0, predict=0)
		self.rebuilds.clear()
		self.frames.clear()
		self.ready = False
		self.sent = CLOCK()
		self.deadline = self.sent + 6
		for event in events:
			self.p.event.post(event)

	def _complete_click(self):
		row = self.row
		self.row = None
		row["frames"] = self.frames
		row["screens"] = self.rebuilds
		rects = [
			(type(f.widget).__name__, f.x, f.y, f.w, f.h)
			for f in self.api.display.focus.focus_list if f.x is not None
		]
		row["geometry"] = hashlib.sha256(repr(rects).encode()).hexdigest()
		if os.getenv("UI_PIXELS"):
			surface = self.api.display.draw.screenshot(self.api.game.interface.surftree)
			row["pixels"] = _digest(self.api, surface)
			if ROUTE == "details":
				row["tiles"] = list(_tiles(self.api, surface))
		self.write(row)
		if "done" not in row:
			raise RuntimeError("No matching frame " + row["name"])
		self.deadline = CLOCK() + .10
		self.reset(row["name"])

	def _complete_round(self):
		import academy_memory
		assert len(self.api.store.academy_distribution_runtime.actors()) == 400
		self.write(dict(
			trial=self.round, seconds=CLOCK() - self.wall, profile=self.profile is not None,
			cpu=time.process_time() - self.cpu, ram=academy_memory.working_set_bytes(),
		))
		if self.round >= int(os.environ.get("UI_TRIALS", "0")):
			if self.profile:
				self.profile.disable()
				self.profile.dump_stats(str(self.output.with_suffix(".prof")))
			self.api.quit()
		self.round += 1
		if os.getenv("UI_MODE") == "paired":
			select_mode(self.api, self.round % 8 in (0, 1, 4, 6))

	def tick(self):
		if CLOCK() < self.deadline:
			if self.row and ROUTE == "computer" and self.api.get_screen("say"):
				if CLOCK() - self.sent > .7 and not self.row.get("dialogue"):
					self.row["dialogue"] = (CLOCK() - self.sent) * 1000
					for kind in self.p.KEYDOWN, self.p.KEYUP:
						self.p.event.post(self.p.event.Event(
							kind, key=self.p.K_RETURN, mod=0, unicode="", scancode=40, repeat=False,
						))
			return
		if self.row:
			self._complete_click()
			return
		if self.api.game.interface.get_ongoing_transition():
			return
		if not self.active:
			if not self.api.get_screen("park" if ROUTE == "park" else "room"):
				return
			self.active = True
			self.write(dict(
				route=ROUTE,
				screens=SCREENS,
				trials=int(os.environ.get("UI_TRIALS", "0")),
				version=self.api.config.version,
				active=bool(getattr(self.api.store.someone_from_rnpcs, "_ap_events", False)),
				actors=len(self.api.store.academy_distribution_runtime.actors()),
				cores=os.cpu_count(),
			))
			self.wall = CLOCK()
			self.cpu = time.process_time()
		name = next(self.steps, None)
		if name is None:
			self._complete_round()
			self.steps = iter(SCREENS)
			name = next(self.steps)
			self.wall = CLOCK()
			self.cpu = time.process_time()
		if self.api.game.interface.restart_interaction:
			self.steps = iter((name, *self.steps))
			return
		if name == SCREENS[0] and self.round == int(os.environ.get("UI_PROFILE", "-1")):
			import cProfile
			self.profile = cProfile.Profile()
			self.profile.enable()
		self.click(name)


def _selects_npc(action):
	if isinstance(action, (tuple, list)):
		return any(_selects_npc(item) for item in action)
	return getattr(action, "field", None) == "choice_npc_"


class HoverProbe(Probe):
	"""Проводит курсор по пяти строкам и проверяет выбор после последнего движения."""

	moves = 150
	rows = 5
	step = None

	def _position(self):
		targets = [
			item for item in self.api.display.focus.focus_list
			if item.x is not None and _selects_npc(getattr(item.widget, "action", None))
		]
		assert len(targets) >= self.rows
		item = targets[self.step % self.rows]
		center = self.api.display.draw.untranslate_point(item.x + item.w / 2, item.y + item.h / 2)
		return tuple(map(int, center))

	def _begin_hover(self):
		self.step = 0
		self.rebuilds.clear()
		self.frames.clear()
		self.previous = None
		self.row["update"] = 0
		self.write(dict(begin=time.time()))

	def _select(self, pos):
		self.write(dict(
			finish=time.time(), frames=self.frames, screens=self.rebuilds,
			update_ms=self.row["update"],
		))
		self.old_npc = getattr(self.api.store, "choice_npc_", None)
		for kind in self.p.MOUSEBUTTONDOWN, self.p.MOUSEBUTTONUP:
			self.p.event.post(self.p.event.Event(
				kind, pos=pos, button=1, touch=False, which=0, clicks=1,
			))
		self.deadline = CLOCK() + 1.1

	def tick(self):
		if CLOCK() < self.deadline:
			return
		if self.step is None:
			if not self.row or self.row["name"] != "choice_character" or "done" not in self.row:
				return super().tick()
			self._begin_hover()

		if self.step > self.moves:
			picked = self.api.store.choice_npc_ != self.old_npc
			closed = not self.api.get_screen("choice_character")
			self.write(dict(picked=picked, closed=closed))
			assert picked and closed
			return self.api.quit()

		pos = self._position()
		self.p.event.post(self.p.event.Event(
			self.p.MOUSEMOTION, pos=pos, rel=(1, 1), buttons=(0, 0, 0), touch=False, which=0,
		))
		self.step += 1
		if self.step > self.moves:
			self._select(pos)


def compare_rosters(api, output):
	"""Сверяет имена и RNG с игрой до открытия меню сна на отдельном стенде."""
	from ap_npc.hooks.event_roster import build

	store = api.store
	roster = build(store, api)
	assert roster is not None
	original = store.all_npc_list
	expected = original()
	assert type(roster()) is type(expected)
	for method in (original, roster, roster, original) * 6:
		state = api.random.getstate()
		start = time.perf_counter_ns()
		actual = method()
		elapsed = (time.perf_counter_ns() - start) / 1e6
		assert actual == expected and api.random.getstate() == state
		with output.open("a", encoding="utf8") as file:
			mode = "original" if method is original else "mod"
			print("roster", mode, len(actual), round(elapsed, 3), file=file)


def begin_sleep(api):
	"""Открывает штатный экран сна после загрузки комнаты и измеряет шкалу времени."""
	import academy_ui_runtime as ui

	assert ROOT.resolve() in Path(api.config.savedir).resolve().parents
	api.store._init_language()
	populate(api)
	store = api.store
	output = ROOT / (os.environ["UI_TAG"] + ".txt")
	assert not output.exists()
	if os.environ.get("AP_QA_ROSTER") == "1":
		compare_rosters(api, output)
	commit = ui.SleepSession.commit
	progress = ui.SleepSession.progress
	render = ui.SleepProgress.render
	drawing = False
	full = None
	started = None
	updates = 0
	cost = 0.0
	peak = 0.0
	ready = time.perf_counter() + 2
	done = False
	menu = os.environ.get("AP_SLEEP_MENU") == "1"
	if os.environ.get("AP_SLEEP_COMPARE") == "1":
		# В отдельном сравнении исключаем дополнительные экраны при исчерпании
		# бюджета тика. Их количество зависит от текущей нагрузки процессора.
		import academy_time_runtime
		academy_time_runtime._SLICE_BUDGET = 999.0
	click = None

	def write(*args):
		with output.open("a", encoding="utf8") as file:
			print(*args, file=file)

	def draw(widget, *args, **kwargs):
		nonlocal drawing
		drawing = True
		try:
			return render(widget, *args, **kwargs)
		finally:
			drawing = False

	def displayed(session, *args, **kwargs):
		nonlocal full
		result = progress(session, *args, **kwargs)
		if drawing and started is not None and full is None and result == session.total:
			full = time.perf_counter()
			write("full", session.applied, session.total)
		return result

	def measure(session, *args, **kwargs):
		nonlocal started, updates, cost, peak, done
		if api.predicting():
			return commit(session, *args, **kwargs)
		now = time.perf_counter()
		if started is None:
			started = now
			api.random.reset()
			api.random.seed(123456)
			write("start", session.total, len(api.config.overlay_functions))
		result = commit(session, *args, **kwargs)
		elapsed = time.perf_counter() - now
		updates += 1
		cost += elapsed
		peak = max(peak, elapsed)
		if result == session.total and not done:
			done = True
			write("wait", round(now + elapsed - full, 3) if full is not None else 0)
			state = [(actor, npc.get("location_npc"), npc.get("activity"), npc.get("_routine_state"))
				for actor, npc in store.academy_distribution_runtime.actors()]
			state.extend((store.hour, store.minute, store.days, api.random.getstate()))
			digest = hashlib.sha256(repr(state).encode()).hexdigest()
			write("finish", round(now + elapsed - started, 3), updates, round(cost, 3),
				round(peak, 3), result, digest)
		return result

	def tick():
		nonlocal ready, click
		if done:
			now = time.perf_counter()
			write("return", round(now - started, 3))
			# Последняя отрисовка часто идёт уже после завершения commit.
			# Без неё у нас нет точки отсчёта для задержки полной шкалы.
			if full is not None:
				write("after_full", round(now - full, 3))
			return api.quit()
		if click is not None and time.perf_counter() >= click:
			click = None
			assert api.get_screen("sleep_interface")
			pos = tuple(map(int, api.display.draw.untranslate_point(950, 950)))
			p = api.display.core.pygame
			for kind in p.MOUSEBUTTONDOWN, p.MOUSEBUTTONUP:
				p.event.post(p.event.Event(kind, button=1, pos=pos, touch=False, which=0, clicks=1))
			return
		if time.perf_counter() < ready or not api.get_screen("sleep_interface" if menu else "room"):
			return
		ready = float("inf")
		api.random.reset()
		api.random.seed(123456)
		random.seed(123456)
		if menu:
			api.restart_interaction()
			click = time.perf_counter() + 1
			return
		store.data_for_beginning = (store.hour, store.minute)
		store.data_about_sleep = [8, 0]
		store.bar_loading_sleep_interface = 0
		api.show_screen("loading_sleep_interface")
		api.restart_interaction()

	ui.SleepSession.commit = measure
	ui.SleepSession.progress = displayed
	ui.SleepProgress.render = draw
	api.config.periodic_callbacks.append(tick)
	api.jump("sleep" if menu else "home")


def _working_set():
	"""Рабочий набор текущего процесса School.exe на Windows x64 в МиБ."""
	import ctypes

	# В PROCESS_MEMORY_COUNTERS два первых DWORD занимают один size_t.
	counters = (ctypes.c_size_t * 12)()
	process = ctypes.c_void_p(-1)
	query = ctypes.windll.psapi.GetProcessMemoryInfo
	if not query(process, ctypes.byref(counters), ctypes.sizeof(counters)):
		raise ctypes.WinError()
	return round(counters[2] / (1024 * 1024), 2)


def measure_schedule(api):
	"""Сверяет прямые переходы или неделю почасовых тиков на отдельной копии игры."""
	import gc

	assert ROOT.resolve() in Path(api.config.savedir).resolve().parents
	output = ROOT / (os.environ["UI_TAG"] + ".jsonl")
	store = api.store
	runtime = store.academy_distribution_runtime
	populate(api)
	started = {}
	collected = Counter()

	def note(phase, info):
		generation = info["generation"]
		if phase == "start":
			started[generation] = time.perf_counter_ns()
		elif generation in started:
			collected[generation] += time.perf_counter_ns() - started.pop(generation)

	offset = 0
	intervals = (60, 60, 1440, 10080)
	if os.environ.get("AP_QA_HOURLY") == "1":
		intervals = (60,) * (7 * 24)
	with output.open("x", encoding="utf8") as file:
		for delta in intervals:
			# normalized_clock возвращает календарь к исходной точке.
			# Для следующего тика смещение отсчитывается от начала серии.
			offset += delta
			store.minute += offset
			with store.academy_time_runtime.normalized_clock(store):
				roster = store.rnpc_runtime_roster()
				collected.clear()
				gc.callbacks.append(note)
				try:
					cpu = time.process_time_ns()
					start = time.perf_counter_ns()
					store.rnpc_routine_tick(roster, full_roster=True)
					elapsed = time.perf_counter_ns() - start
					cpu = time.process_time_ns() - cpu
				finally:
					gc.callbacks.remove(note)

				rows = [
					(actor, npc.get("location_npc"), npc.get("activity"),
						npc.get("_routine_state"), runtime._due.get(actor), npc.get("npc_activity"),
						npc.get("is_sleeping"), npc.get("_routine_fatigue"))
					for actor, npc in runtime.actors()
				]
				payload = json.dumps((rows, api.random.getstate()), sort_keys=True, default=str)
				result = dict(
					count=len(rows), minutes=delta, elapsed_ms=elapsed / 1e6, cpu_ms=cpu / 1e6,
					rss_mib=_working_set(),
					gc_ms=[collected[i] / 1e6 for i in range(3)],
					digest=hashlib.sha256(payload.encode()).hexdigest(),
				)
				print(json.dumps(result), file=file, flush=True)
			store.minute -= offset
	api.quit()


def begin(api):
	"""Запускает сценарий из комнаты после загрузки копии qa-current."""
	if ROUTE == "sleep":
		return begin_sleep(api)
	if ROUTE == "schedule":
		return measure_schedule(api)
	mode = os.getenv("UI_MODE")
	if mode == "paired":
		select_mode(api, False)
	if ROUTE == "desktop":
		# В 0.983 перед экраном компьютера может прерваться диалог. Этот маршрут
		# проверяет только экран по отдельному событию стенда, без сценария входа.
		show = api.store.Show("computer", api.store.dissolve)
		api.config.underlay.insert(0, api.display.behavior.Keymap(K_F6=show))
	hover = os.getenv("UI_HOVER") == "1"
	if hover:
		assert ROUTE == "park" and ROOT.resolve() in Path(api.config.savedir).resolve().parents
		HoverProbe(api)
	else:
		Probe(api)
	if mode in ("on", "paired"):
		select_mode(api, True)
	populate(api)
	if hover:
		for _, record in api.store.academy_distribution_runtime.actors():
			record["contact_npc"] = 1
	assert api.store.academy_ui_animations_enabled()
	api.jump("park1" if ROUTE == "park" else "home")
