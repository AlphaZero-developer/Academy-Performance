"""Видимый стенд для разговора в парке и пропуска часа в комнате."""

import hashlib
import os
import sys
import time
from collections import deque
from pathlib import Path

from ui_latency import Probe, ROOT, observe, populate, position

_SAY_WAIT = 3.8
_MENU_WAIT = 1.2
_GENERATED_SETTLE = 3.5
_GENERATED_MENU_WAIT = 2.5
_SETTLE = 0.65
_CARD_WAIT = 0.1 if os.environ.get("AP_QA_QUICK_CARD") == "1" else _SETTLE
_TIMEOUT = 20
_HOUR = 60
_DAY = 24 * _HOUR
_SKIP = (1695, 126)
_CONFIRM = (963, 701)
_ADVANCE = (938, 905)
_probe = None


def _digest(value):
	return hashlib.sha256(repr(value).encode()).hexdigest()


def _minutes(store):
	return store.hour * _HOUR + store.minute


class InputQueue:
	"""Измеряет ожидание в SDL до чтения события главным циклом Ren'Py."""

	def __init__(self, api):
		self.events = api.display.core.pygame.event
		self.kind = self.events.register("AP_SAVE_INPUT")
		self.pending = deque()
		interface = type(api.game.interface)
		for method in ("event_poll", "event_wait"):
			setattr(interface, method, self.observe(getattr(interface, method)))

	def post(self, stage):
		"""Ставит метку без привязки к клавише или действию игрока."""
		event = self.events.Event(self.kind)
		self.pending.append((stage, time.perf_counter()))
		self.events.post(event)

	def observe(self, receive):
		"""Поглощает только метки стенда и сохраняет порядок остальных событий."""
		def read(interface):
			event = receive(interface)
			while event.type == self.kind:
				now = time.perf_counter()
				stage, start = self.pending.popleft()
				delay = round((now - start) * 1000, 3)
				_probe.stages.setdefault("queue_" + stage + "_ms", []).append(delay)
				event = receive(interface)
			return event

		return read


def _row(api):
	for item in api.display.focus.focus_list:
		actions = getattr(item.widget, "action", None)
		if item.x is None or not isinstance(actions, (tuple, list)):
			continue
		for action in actions:
			if getattr(action, "field", None) == "npc_id":
				return action.value, (item.x + item.w / 2, item.y + item.h / 2)
	raise AssertionError("Нет доступных персонажей в парке")


class Interaction(Probe):
	"""Один процесс. Повтор загружает тот же слот с прогретыми ресурсами."""

	def __init__(self, api, route):
		super().__init__(api)
		self.route = route
		self.generated = False
		self.stages = {}
		self.queue = None
		self.detached = []
		self.last_frame = None
		self.new_trees = 0
		module = sys.modules.get("ap_npc.hooks.save_frames")
		if module is not None:
			observe(module, "_draw", self.present)
		self.actor = None
		self.reset_run(False)

	def reset_run(self, repeated):
		self.stages.clear()
		self.repeated = repeated
		self.phase = "wait"
		self.deadline = time.perf_counter() + 2
		self.started = None
		self.rendered = None
		self.current_line = None

	def click_at(self, point):
		physical = self.api.display.draw.untranslate_point(*point)
		self.post(tuple(map(int, physical)))

	def post(self, pos):
		for kind in self.p.MOUSEBUTTONDOWN, self.p.MOUSEBUTTONUP:
			event = self.p.event.Event(kind, button=1, pos=pos, touch=False, which=0, clicks=1)
			self.p.event.post(event)

	def measure(self, phase, point):
		self.phase = phase
		self.rendered = None
		self.ready = False
		self.frames.clear()
		self.detached.clear()
		self.last_frame = None
		self.new_trees = 0
		self.rebuilds.clear()
		self.started = time.perf_counter()
		self.deadline = self.started + _TIMEOUT
		self.click_at(point)

	def update(self, start, end, result, screen, *args):
		if result is not None and self.started is not None:
			self.rebuilds[screen.screen_name[0]] += 1

	def render(self, start, end, result, screen, *args):
		if self.started is None:
			return
		if screen.screen_name != ("say",):
			return
		what = screen.scope.get("what")
		if what and what != self.current_line:
			self.rendered = what

	def _visible(self):
		api = self.api
		if self.phase == "hour":
			return (
				_minutes(api.store) == self.target
				and api.get_screen("room") is not None
				and not api.get_screen("waste_time_interface")
			)
		if self.phase == "preview":
			# Карточка встроена в park. После её отрисовки кнопка строки
			# меняет действие с выбора NPC на начало разговора.
			for item in api.display.focus.focus_list:
				actions = getattr(item.widget, "action", None)
				if not isinstance(actions, (tuple, list)):
					continue
				if any(getattr(action, "label", None) == "npc" for action in actions):
					return api.store.menu_npc_z_e1 == 1
			return False
		return self.rendered is not None

	def present(self, start, end, result, display, frame):
		"""Учитывает только завершившиеся показы копии, отдельно от кадров игры."""
		if self.started is not None and not self.ready:
			self.detached.append(round((end - self.started) * 1000, 3))
			self.new_trees += frame is not self.last_frame
			self.last_frame = frame

	def frame(self, start, end, result, interface, root, fullscreen, draw):
		if not draw or self.started is None or self.ready:
			return
		self.frames.append(round((end - self.started) * 1000, 3))
		if not self._visible() or interface.get_ongoing_transition():
			return
		self.ready = True
		self.current_line = self.rendered
		delay = _SETTLE if self.phase == "hour" else _SAY_WAIT
		if self.phase == "preview":
			delay = _CARD_WAIT
		self.deadline = end + delay

	def report(self):
		if not self.ready:
			raise AssertionError("Нет целевого кадра " + self.phase)
		if self.queue and self.queue.pending:
			raise AssertionError("Не все метки автосохранения дошли до цикла событий")
		if self.queue and self.phase == "greeting":
			for stage in ("slots", "purge", "dump", "return"):
				if not self.stages.get("queue_" + stage + "_ms"):
					raise AssertionError("Нет замера очереди на этапе " + stage)
		presented = sorted(self.frames + self.detached)
		self.write(
			dict(
				phase=self.phase,
				repeated=self.repeated,
				elapsed_ms=self.frames[-1],
				peak_ms=max(b - a for a, b in zip([0] + self.frames, self.frames)),
				display_peak_ms=max(b - a for a, b in zip([0] + presented, presented)),
				detached=self.detached,
				new_trees=self.new_trees,
				stages=self.stages if self.phase == "greeting" else {},
				frames=self.frames,
				screens=self.rebuilds,
				line=_digest(self.current_line),
				rng=_digest(self.api.random.getstate()),
				minutes=_minutes(self.api.store),
			)
		)
		self.started = None

	def open_menu(self):
		park = self.route == "dialogue"
		if not self.api.get_screen("park" if park else "room"):
			return
		self.target = (_minutes(self.api.store) + _HOUR) % _DAY
		if self.route == "direct":
			self.measure("hour", _SKIP)
			return
		self.post(position(self.api, "rnpcs_in_interface_" if park else "waste_time_interface"))
		self.phase = "menu"
		delay = _GENERATED_MENU_WAIT if self.generated else _MENU_WAIT
		self.deadline = time.perf_counter() + delay

	def repeat_saves(self):
		"""Измеряет четыре повторных сохранения в одной сессии без нового ввода."""
		import academy_npc_persistence as saves

		saves.flush_saves()
		for index in range(4):
			self.stages.clear()
			self.detached.clear()
			self.last_frame = None
			self.new_trees = 0
			self.ready = False
			self.started = time.perf_counter()
			try:
				saves.save_slots(self.api, ("auto-npc",), screenshot=None)
			finally:
				self.started = None
			saves.flush_saves()
			rows = sum(len(entry.objects) for entry in self.api.game.log.log)
			self.write(dict(
				phase="save", index=index, rows=rows, stages=self.stages, new_trees=self.new_trees,
			))
		return self.api.quit()

	def tick(self):
		if time.perf_counter() < self.deadline:
			return
		if self.phase == "wait":
			return self.open_menu()
		if self.phase == "menu":
			if self.route == "slider":
				return self.measure("hour", _CONFIRM)
			actor, self.point = _row(self.api)
			if self.repeated:
				assert actor == self.actor
			self.actor = actor
			return self.measure("preview", self.point)

		self.report()
		if self.phase == "preview":
			return self.measure("greeting", self.point)
		if self.phase == "greeting":
			assert self.api.store.npc_id == self.actor
			if os.environ.get("AP_QA_REPEAT_SAVES") == "1":
				return self.repeat_saves()
			if self.generated:
				self.write(dict(stages=self.stages))
				return self.api.quit()
			# В малых популяциях у первого доступного NPC после приветствия
			# может открыться выбор. Для замера очереди достаточно первой реплики.
			if not self.repeated and not self.queue:
				return self.measure("narration1", _ADVANCE)
		if self.phase == "narration1":
			return self.measure("narration2", _ADVANCE)
		if not self.repeated:
			self.phase = "loading"
			return self.api.load("qa-current")
		self.api.quit()


def begin(api):
	"""Запускается из after_load только в тестовой копии с отдельными сохранениями."""
	global _probe
	assert ROOT.resolve() in Path(api.config.savedir).resolve().parents
	route = os.environ["UI_SCENARIO"]
	assert route in ("dialogue", "direct", "slider")
	# Переход из after_load опережает стандартную инициализацию стилей namebox.
	api.store._init_language()
	populate(api)
	api.store.minute_for_waste = _HOUR
	if _probe is None:
		_probe = Interaction(api, route)
		if route == "dialogue":
			_measure_save(api)
	else:
		_probe.reset_run(True)
		if _probe.tick not in api.config.periodic_callbacks:
			api.config.periodic_callbacks.append(_probe.tick)
	api.jump("park1" if route == "dialogue" else "home")


def generated(api):
	"""Один разговор сразу после штатной генерации, без подмены анкет."""
	global _probe
	assert ROOT.resolve() in Path(api.config.savedir).resolve().parents
	assert _probe is None
	api.store._init_language()
	api.random.reset()
	api.random.seed(123456)
	_probe = Interaction(api, "dialogue")
	_probe.generated = True
	_probe.deadline = time.perf_counter() + _GENERATED_SETTLE
	_probe.write(dict(actors=len(api.store.academy_distribution_runtime.actors())))
	_measure_save(api)
	api.jump("park1")


def _measure_save(api):
	import academy_npc_persistence as saves

	if os.environ.get("AP_QA_INPUT") == "1":
		# В repeat_saves весь цикл выполняется внутри одного periodic_callback.
		# До выхода из него Ren'Py не может прочитать ни одной метки.
		if os.environ.get("AP_QA_REPEAT_SAVES") == "1":
			raise ValueError("Для AP_QA_INPUT отключите AP_QA_REPEAT_SAVES")
		_probe.queue = InputQueue(api)

	def measure(owner, attribute, name):
		original = getattr(owner, attribute)

		def timed(*args, **kwargs):
			if _probe.phase != "greeting" or _probe.started is None:
				return original(*args, **kwargs)

			if _probe.queue and name in ("slots", "purge", "dump"):
				_probe.queue.post(name)
			start = time.perf_counter()
			cpu_start = time.thread_time()
			result = original(*args, **kwargs)
			cpu = time.thread_time() - cpu_start
			elapsed = time.perf_counter() - start
			if _probe.queue and name == "slots":
				_probe.queue.post("return")
			if name == "record":
				_probe.stages["record_type"] = type(result).__name__

			# Разрешение счётчика CPU в Windows ниже, чем у perf_counter.
			# Разницу нельзя приписывать конкретному источнику ожидания.
			_probe.stages.setdefault(name, []).append(round(elapsed * 1000, 3))
			_probe.stages.setdefault(name + "_cpu", []).append(round(cpu * 1000, 3))
			if name in ("record", "slots"):
				begin = (start - _probe.started) * 1000
				end = begin + elapsed * 1000
				shown = [t for t in _probe.detached if begin < t < end]
				gaps = [b - a for a, b in zip([begin] + shown, shown + [end])]
				_probe.stages.setdefault(name + "_peak", []).append(round(max(gaps), 3))
				_probe.stages.setdefault(name + "_peak_index", []).append(gaps.index(max(gaps)))
				_probe.stages.setdefault(name + "_presented", []).append(len(shown))
			return result

		setattr(owner, attribute, timed)

	measure(saves._PortableNpcSnapshot, "prepare", "prepare")
	measure(type(api.game.log), "purge_unreachable", "purge")
	measure(api.loadsave, "dump", "dump")
	measure(saves, "_prepare_save_record", "record")
	measure(saves, "save_slots", "slots")
