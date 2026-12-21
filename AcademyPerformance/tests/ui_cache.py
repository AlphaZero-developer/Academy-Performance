"""Сверка ключей UI с кодом игры 0.983 без загрузки DLL и создания окна."""

import functools
import gc
import io
import pickle
import sys
import tempfile
import weakref
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace as NS


GAME = Path(__file__).resolve().parents[2] / "game"
sys.path[:0] = [
	str(GAME / "modifications" / "academy_performance_mod"),
	str(GAME / "python-packages"),
	str(GAME),
]

import academy_sprite_crops as crops
import academy_sprite_effects as effects
import academy_ui_lists as lists
from ap_npc import diagnostics
from ap_npc.hooks import assets, attributes, choice, dialogue, interface, motion, serialization
from ap_npc.hooks import replace, sprites


def test_stats():
	store = NS(stats_mc=lambda actor: actor.power + actor.bonus + actor.extra_info)
	store.buff_for_cinema_attribute = {"active": [0]}
	store.mc_appearance = {"appearance": {"features_of_appearance_npc": {"value": 2}}}
	key = attributes.build(lists)
	for value in (None, 0, False, [], (), 3.5, "тест", {}, set()):
		store.power = value
		store.stats_forces_gg = value
		store.extra_info = value
		store.buff_for_cinema_attribute["active"].append(value)
		store.mc_appearance["appearance"]["features_of_appearance_npc"]["value"] = value
		assert key(store) == lists.mc_stats_key(store)
	store.stats_mc = lambda actor: actor.new_field
	store.new_field = 7
	assert key(store) == lists.mc_stats_key(store)
	del store.new_field
	assert key(store) == lists.mc_stats_key(store)


class ImageBase:
	cache = True
	optimize_bounds = True
	mipmap = None
	rle = None
	const_size = True
	predict_one = effects._predict_one

	def __init__(self, *args, **kwargs):
		self.identity = (type(self).__name__, *args, *kwargs.items())

	def __eq__(self, other):
		return isinstance(other, ImageBase) and self.identity == other.identity

	def __hash__(self):
		return hash(self.identity)

	def get_oversample(self):
		return 1


class Image(ImageBase):
	predict_one = crops._predict_one
	pixel_perfect = False

	def __init__(self, filename):
		super().__init__(filename)
		self.filename = filename

	def get_oversampled_image(self):
		return self


class Rotozoom(ImageBase):
	def __init__(self, image, angle, scale):
		super().__init__(image, angle, scale)
		self.image = image


def test_images():
	path = "gui/button.png"
	prefixes = [""]
	available = {path}
	images = []
	im = NS(Image=Image, ImageBase=ImageBase, Rotozoom=Rotozoom, Composite=None, AlphaMask=None)
	im.cache = NS(cache={})
	api = NS(
		display=NS(im=im, predict=NS(image=images.append, displayable=lambda d: None)),
		loader=NS(get_prefixes=lambda directory: prefixes, loadable_core=available.__contains__),
		config=NS(expand_texture_bounds=2, optimize_texture_bounds=True),
		write_log=lambda text: None,
	)
	crops._renpy = effects._renpy = api
	crops._CompactImage = crops._make_compact_class()
	effects._CompactEffect, effects._BlankCanvas = effects._make_classes()
	effects._supported = (Rotozoom,)
	crops._images[path] = crops._record((40, 50), (1, 2, 20, 20))
	crops._images["tl/en/" + path] = crops._record((40, 50), (2, 1, 10, 10))
	originals = crops.metadata, Image.predict_one, ImageBase.predict_one, lists.mc_stats_key
	image = Image(path)
	zoom = Rotozoom(image, 0, .75)
	for _ in range(2):
		with ExitStack() as cleanup:
			interface.install(api, cleanup)
			assert Image.predict_one._ap_sprites
			for source, original in ((image, originals[1]), (zoom, originals[2])):
				for prefix in ("", "tl/en/", ""):
					prefixes[:] = [prefix, ""]
					available.add(prefix + path)
					assert crops.metadata(path) is originals[0](path)
					original(source)
					# Имитация включения мода после загрузки текстуры движком.
					loaded = images[-1]
					im.cache.cache[loaded] = NS(what=loaded)
					source.predict_one()
					assert images[-1] is loaded
					im.cache.cache.clear()
					del loaded
					source.predict_one()
					assert images[-1] is images[-2]
					assert images[-1].identity == images[-3].identity
					api.config.expand_texture_bounds += 1
					source.predict_one()
					assert images[-1] is not images[-2]
					reference = weakref.ref(images[-1])
					images.clear()
					gc.collect()
					assert reference() is None
			for other in ("gui/../x", "gui/CG/b.png", "images/gui/button.png", None):
				assert crops.metadata(other) is originals[0](other)
			assert not sprites.install(api, cleanup, crops, effects)
		assert originals == (
			crops.metadata, Image.predict_one, ImageBase.predict_one, lists.mc_stats_key,
		)


def test_asset_search():
	name = "character/npc/new/body/a.png"
	with tempfile.TemporaryDirectory() as folder:
		root = Path(folder)
		config = NS(searchpath=["mods", "game"], basedir=folder)
		calls = []

		def resolve(path):
			calls.append(path)
			for base in config.searchpath:
				candidate = root / base / path
				if candidate.exists():
					return candidate
			return None

		loader = NS(lower_map={}, transpath=resolve)
		search = assets._Search(loader, config)
		assert search.transpath(name) is None and not calls
		assert search.transpath("gui/a.png") is None and calls == ["gui/a.png"]
		for base in ("game", "mods"):
			path = root / base / name
			path.parent.mkdir(parents=True)
			path.touch()
			assert assets._Search(loader, config).transpath(name) == path


def test_hover():
	class Base:
		def __call__(self):
			return "restart"

	# Движок определяет обработчик в общем сценарии действий.
	Base.__call__.__code__ = Base.__call__.__code__.replace(co_filename="00action_data.rpy")

	class Action(Base):
		name = "random"

		def __init__(self, value):
			self.value = value

	screen = NS(scope={"random": -1}, screen_name=("choice_character",))
	text = object()
	idle = object()
	predicted = []
	hover = NS(predict_one=lambda: predicted.append(True))
	box = NS(children=[idle, text])
	button = NS(_location=choice._ROW, hovered=Action(2), unhovered=Action(-1), child=box)
	redraws = []
	api = NS(
		store=NS(SetScreenVariable=Action), config=NS(predict_callbacks=[]),
		current_screen=lambda: screen, get_screen=lambda name: screen, write_log=print,
		display=NS(
			focus=NS(get_focused=lambda: button), layout=NS(MultiBox=NS),
			im=NS(Alpha=lambda path, value: idle, Image=lambda path: hover),
			render=NS(invalidate=lambda box: None, redraw=lambda box, delay: redraws.append(box)),
		),
	)
	for _ in range(2):
		with ExitStack() as cleanup:
			choice.install(api, cleanup)
			api.config.predict_callbacks[0]()
			assert predicted.pop()
			assert button.hovered() is None
			assert screen.scope["random"] == 2 and box.children == [hover, text]
			assert button.unhovered() is None
			assert screen.scope["random"] == -1 and box.children == [idle, text]
			assert Action(2)() == "restart"
			with ExitStack() as changed:
				replace(changed, screen, "screen_name", ("other",))
				assert button.hovered() == "restart"
			assert redraws == [box, box]
			redraws.clear()
		assert button.hovered() == "restart" and not api.config.predict_callbacks


class Function:
	def execute(self, trans, st, state, events):
		return "continue", True, self.function(st)


def test_motion():
	api = NS(game=NS(interface=NS(frame_duration=1 / 200)), write_log=print)
	effects = NS(
		spinner=lambda st: 1 / 60, rotation=lambda seconds, st: 1 / 60,
		pulse=lambda st: 1.0, blink=lambda st: 1 / 60,
	)
	statement = Function()

	def delay(function):
		statement.function = function
		return statement.execute(None, 1, True, None)[2]

	with ExitStack() as cleanup:
		motion.install(api, cleanup, sys.modules[__name__], effects)
		assert delay(effects.spinner) == 0
		assert delay(functools.partial(effects.rotation, 2)) == 0
		assert delay(effects.pulse) == 1
		assert delay(lambda st: 1 / 60) == 1 / 60
		api.game.interface.frame_duration = 1 / 60
		assert delay(effects.blink) == 1 / 60
	api.game.interface.frame_duration = 1 / 200
	assert delay(effects.spinner) == 1 / 60


def test_dialogue():
	pending = []
	callbacks = []
	cache = NS(keep_preloading=True, preload_image=pending.append)
	im = NS(cache=cache, FactorScale=lambda path, scale: (path, scale))
	config = NS(predict_callbacks=callbacks, optimize_texture_bounds=True)
	store = NS(npc_id="npc1", hour=15, persistent=NS(shadow_from_RNPCs=True))
	api = NS(
		config=config, display=NS(im=im), store=store, write_log=print,
		get_screen=lambda name: None,
	)
	loading = NS(
		_active_view=None, _active_owner="npc1", _ROOTS=("character/npc/",),
		_world_present=lambda: True,
		_active_sources=("character/npc/a", "character/npc/b", "other"),
		_active_missing={"character/npc/b"},
		shadow_predictions=lambda paths, images, hour, ground: [(tuple(paths), hour, ground)],
	)
	with ExitStack() as cleanup:
		dialogue.install(api, cleanup, loading, NS(_candidate=lambda image: image))
		callbacks[0]()
		assert not pending
		store.in_interface_ = "rnpcs_in_interface_"
		callbacks[0]()
		assert pending == [(path, 0.5) for path in dialogue._BUTTON]
		pending.clear()
		store.in_interface_ = None
		loading._active_view = "card"
		callbacks[0]()
		assert pending == [(path, 0.5) for path in dialogue._BUTTON] + [
			(("character/npc/a",), 15, True)
		]
		pending.clear()
		store.npc_id = "npc2"
		callbacks[0]()
		assert len(pending) == 3
		cache.keep_preloading = False
		callbacks[0]()
		assert len(pending) == 3
	assert not callbacks


class HistoryDict(dict):
	def __reduce_ex__(self, protocol):
		if hasattr(self, "page"):
			return type(self), (), None, None, iter(self.page.items())
		return object.__reduce_ex__(self, protocol)


class HistoryList(list):
	pass


def test_serialization():
	from contextvars import ContextVar
	from ap_npc.hooks.frozen import PendingRecord

	api = NS(revertable=NS(RevertableDict=HistoryDict, RevertableList=HistoryList))
	api.config = NS(manage_gc=True)
	records = NS(
		_reduce=HistoryDict.__reduce_ex__, _page=lambda item: getattr(item, "page", None),
		_originals={"items": dict.items, "__reduce_ex__": object.__reduce_ex__},
		_snapshot_items_view=HistoryDict.items,
	)
	page = HistoryDict()
	page.page = {"field": 0}
	row = HistoryDict(empty=None, page=page)
	items = HistoryList([row, row, page])
	row["cycle"] = items
	items.extra = row
	row.extra = items

	table = serialization.reducers(api, records)
	assert table is not None
	output = io.BytesIO()
	serialization.dump(items, output, table)
	assert output.getvalue() == pickle.dumps(items, protocol=pickle.HIGHEST_PROTOCOL)
	loaded = pickle.loads(output.getvalue())
	assert loaded[0] is loaded[1] is loaded.extra
	assert loaded[0]["cycle"] is loaded[0].extra is loaded
	assert loaded[2] == {"field": 0} and loaded[2] is loaded[0]["page"]

	def original(data, stream, highest=False):
		return "fallback"

	api.loadsave = NS(dump=original)
	api.game = NS(log=items)
	api.write_log = print
	codec = NS(pickle=pickle, dump=original, PROTOCOL=5)
	data = ({}, items)
	with ExitStack() as cleanup:
		prepare = serialization.install(
			api, cleanup, records, codec, lambda stream: api.loadsave.dump(data, stream)
		)
		assert api.loadsave.dump(data, io.BytesIO()) == "fallback"
		stream = io.BytesIO()
		prepare(stream)
		assert stream.getvalue() == pickle.dumps(data, protocol=5)
		records._originals["items"] = None
		assert prepare(io.BytesIO()) == "fallback"
	assert api.loadsave.dump is original

	def record():
		stream = io.BytesIO()
		api.loadsave.dump(data, stream)
		return NS(log=stream.getvalue())

	with ExitStack() as cleanup:
		records._originals["items"] = dict.items
		active = ContextVar("test_auto", default=None)
		available = False

		def capture(value):
			assert value is data
			return ("copy",) if available else None

		shown = []

		def frames(prepare, pause_gc):
			shown.append(prepare)
			return prepare()

		prepare = serialization.install(
			api, cleanup, records, codec, record, background=(active, capture), frames=frames
		)
		token = active.set([])
		try:
			expected_log = pickle.dumps(data, protocol=5)
			assert prepare().log == expected_log
			available = True
			task = prepare()
			assert isinstance(task, PendingRecord)
			assert task.graph == ("copy",) and task.record.log == b""
		finally:
			active.reset(token)
		assert prepare().log == expected_log
		assert shown == [record, record]

	def fail():
		assert gc.isenabled() == expected
		raise OSError("snapshot")

	with ExitStack() as cleanup:
		cleanup.callback(gc.enable if gc.isenabled() else gc.disable)
		prepare = serialization.install(api, cleanup, records, codec, fail)
		for managed, enabled in ((True, True), (True, False), (False, True)):
			api.config.manage_gc = managed
			if enabled:
				gc.enable()
			else:
				gc.disable()
			expected = enabled and not managed
			try:
				prepare()
			except OSError:
				assert gc.isenabled() == enabled
				assert api.loadsave.dump(data, io.BytesIO()) == "fallback"
			else:
				raise AssertionError("snapshot exception missing")


def test_sleep_choice():
	from ap_npc.hooks import events

	draws = []

	def choose(items):
		draws.append(tuple(items))
		return items[0]

	class Retry(dict):
		attempts = 0

		def get(self, key, default):
			self.attempts += 1
			if self.attempts == 1:
				raise KeyError(key)
			return super().get(key, default)

	store = NS(
		npc1={}, npc2={"pregnancy_event": None}, npc3=Retry(pregnancy_event=1),
		npc4={"pregnancy_event": True}, guest={"pregnancy_event": 1},
		list=list, renpy=NS(random=NS(choice=choose)),
		all_npc_list=lambda: ["npc2", "npc7", "npc3", "guest", "npc4", "npc1"],
	)
	store.eval = lambda expr: eval(expr, vars(store))
	assert events._select(store, None, events._SLEEP) == "npc3"
	assert draws == [("npc3", "guest", "npc4")] and store.npc3.attempts == 2
	store.npc3, store.guest, store.npc4 = {}, {}, {}
	assert events._select(store, None, events._SLEEP) == "npc1"
	assert draws[-1] == ("npc1",)


def test_sleep():
	from ap_npc.hooks import sleep

	class Session:
		applied = 19

		def progress(self, now=None):
			return 480

		def commit(self, complete=False, now=None):
			self.applied = self.progress() if complete else self.applied + 1
			return self.applied

	class Widget:
		session = Session()

		def render(self, fail=False):
			if fail:
				raise RuntimeError()
			return self.session.progress()

	api = NS(write_log=print)
	widget = Widget()
	session = widget.session
	original = Session.commit
	runtime = sys.modules[__name__]
	with ExitStack() as cleanup:
		for name, value in (("SleepSession", Session), ("SleepProgress", Widget)):
			setattr(runtime, name, value)
			cleanup.callback(delattr, runtime, name)
		sleep.install(api, cleanup, runtime)
		assert widget.render() == 19 and session.progress() == 480
		assert session.commit() == 20 and widget.render() == 20
		try:
			widget.render(fail=True)
		except RuntimeError:
			assert session.progress() == 480
		else:
			raise AssertionError("render exception missing")
		assert session.commit(complete=True) == 480 and widget.render() == 480
	assert Session.commit is original
	session.applied = 1
	assert widget.render() == 480


def test_save_frames():
	from ap_npc.hooks import save_frames

	now = 0.0
	draws = []
	messages = []
	interface = NS(frame_time=42, surftree=object(), fullscreen_video=False)
	view = NS(live_count=1, render=lambda *args: interface.frame_time)
	presentation = NS(
		_view=None, _root=object(), _pending=[], _pending_scrolls=[],
		capture=lambda api, tree: view, release=lambda view: None,
	)
	runtime = NS(active=lambda: False, _can_yield=lambda: True)
	display = NS(
		core=NS(get_time=lambda: now, pygame=NS(event=NS(pump=lambda: None))),
		draw=NS(draw_screen=draws.append), render=NS(check_redraws=lambda: False),
	)
	api = NS(
		game=NS(interface=interface), display=display, write_log=messages.append,
		config=NS(screen_width=1280, screen_height=720),
	)

	def prepare():
		nonlocal now
		save_frames.checkpoint()
		now += 0.05
		save_frames.checkpoint()
		save_frames.checkpoint()
		assert interface.frame_time == 42
		return "record"

	with ExitStack() as cleanup:
		replace(cleanup, save_frames, "time", NS(perf_counter=lambda: now))
		cleanup.callback(setattr, diagnostics, "_last", diagnostics._last)
		diagnostics._last = 0.0
		replace(cleanup, diagnostics, "_seen", set())
		replace(cleanup, diagnostics, "_repeats", diagnostics.Counter())
		replace(cleanup, diagnostics, "_enabled", True)
		run = save_frames.build(api, presentation, runtime)
		assert run(prepare, False) == "record" and draws == [0.05]
		presentation._pending.append("queued")
		assert run(prepare, False) == "record" and len(draws) == 1
		presentation._pending.clear()
		view.live_count = 0
		assert run(prepare, False) == "record" and len(draws) == 1
		view.live_count = 1
		interface.fullscreen_video = True
		assert run(prepare, False) == "record" and len(draws) == 1
		interface.fullscreen_video = False

		def fail(frame):
			raise RuntimeError("private")

		display.draw.draw_screen = fail
		assert run(prepare, False) == "record"
		assert "RuntimeError" in messages[0] and "private" not in messages[0]
		assert save_frames._active.get() is None
		try:
			run(lambda: 1 / 0, False)
		except ZeroDivisionError:
			assert save_frames._active.get() is None
		else:
			raise AssertionError("snapshot exception missing")

		collected = []
		fake_gc = NS(
			get_count=lambda: (25001, middle, 0), get_threshold=lambda: (25000, 10, 10),
			collect=collected.append,
		)
		replace(cleanup, save_frames, "gc", fake_gc)
		display.draw.draw_screen = draws.append
		run = save_frames.build(api, presentation, runtime)
		for middle in (10, 11, 12):
			assert run(prepare, True) == "record"
		assert collected == [0]


def test_diagnostics():
	def fail():
		raise ValueError("private")

	messages = []
	with ExitStack() as cleanup:
		replace(cleanup, diagnostics, "_interval", 10)
		replace(cleanup, diagnostics, "_enabled", True)
		replace(cleanup, diagnostics, "time", NS(perf_counter=lambda: instant))
		check = diagnostics.measure_ui(messages.append, "UI test", fail)
		for instant in (1, 2, 12):
			try:
				check()
			except ValueError:
				continue
			raise AssertionError("exception missing")
	assert len(messages) == 3 and "ValueError" in messages[0]
	assert "repeats=2" in messages[1] and "calls=3" in messages[2]
	assert "private" not in repr(messages)
	with ExitStack() as cleanup:
		replace(cleanup, diagnostics, "_enabled", False)
		assert diagnostics.measure_ui(messages.append, "UI test", fail) is fail


if __name__ == "__main__":
	test_stats()
	test_images()
	test_asset_search()
	test_hover()
	test_motion()
	test_dialogue()
	test_serialization()
	test_sleep_choice()
	test_sleep()
	test_save_frames()
	test_diagnostics()
	print("PASS UI signatures, resources, weak references, toggle and diagnostics")
