"""Сверка ключей UI с кодом игры без создания окна."""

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
	str(Path("game/python-packages").resolve()),
	str(Path("game").resolve()),
]

import academy_sprite_crops as crops
import academy_sprite_effects as effects
import academy_ui_lists as lists
from ap_npc import diagnostics
from ap_npc.hooks import assets, attributes, choice983 as choice, dialogue, interface, motion, serialization
from ap_npc.hooks import replace, sprites, watch


def test_roster_subscriptions():
	import academy_distribution_runtime as runtime

	class Record(dict):
		pass

	class Label(str):
		pass

	child = Record(active=True, amount=2, label=Label("a"), key=b"k", price=1.5)
	root = Record(child=child, items=[child, None])
	root["cycle"] = root
	original = runtime._watch

	def snapshot():
		with ExitStack() as cleanup:
			replace(cleanup, runtime, "_watches", {})
			replace(cleanup, runtime, "_plain", set())
			runtime._watch(root, "first", frozenset(("items",)), depth=1)
			runtime._watch(child, "second", frozenset(("amount",)))
			return [
				(identity, id(reference()), actors, fields)
				for identity, (reference, actors, fields) in runtime._watches.items()
			], runtime._plain

	expected = snapshot()
	assert len(expected[0]) == 2 and expected[1] == {"first"}
	with ExitStack() as cleanup:
		watch.install_roster(runtime, cleanup, print)
		assert runtime._watch.__wrapped__ is original
		assert snapshot() == expected
	assert runtime._watch is original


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
	api.game = NS(preferences=NS(language=None))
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
					api.game.preferences.language = prefix or None
					getattr(crops, "_compact_sources", {}).clear()
					getattr(effects, "_candidates", {}).clear()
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


def test_software_panels():
	try:
		import pygame_sdl2 as pygame
	except ImportError:
		sys.path.insert(0, str(Path.cwd()))
		import renpy.pygame as pygame
	from ap_npc.hooks import save_frames, software

	class Render:
		def __init__(self, width, height):
			self.children = []

		def blit(self, surface, position):
			self.children.append((surface, position))

		def depends_on(self, child):
			self.child = child

	class Frame:
		tile = False

		def sw_render(self, child, *size):
			result = Render(*size[:2])
			result.blit(object(), (0, 0))
			result.depends_on(child)
			return result

	api = NS(display=NS(render=NS(Render=Render)), write_log=lambda message: None)
	frame = Frame()
	source = pygame.Surface((12, 12), pygame.SRCALPHA, 32)
	source.fill((100, 10, 20, 255))
	child = NS(render_to_texture=lambda alpha: source)
	next_child = NS(render_to_texture=lambda alpha: source)
	size = (900, 600, 4, 4, 4, 4)
	with ExitStack() as cleanup:
		images = sys.modules[__name__]
		images.Frame = Frame
		cleanup.callback(delattr, images, "Frame")
		software.install_frames(api, cleanup, images)
		assert frame.sw_render(child, *size).children != frame.sw_render(child, *size).children
		active = NS(view=None)
		token = save_frames._active.set(active)
		cleanup.callback(save_frames._active.reset, token)
		assert frame.sw_render(child, *size).children
		source.fill((100, 10, 20, 0))
		first = frame.sw_render(child, *size)
		second = frame.sw_render(next_child, *size)
		assert second is not first and second.child is next_child
		assert not first.children and not second.children
		source.set_at((11, 11), (0, 0, 0, 1))
		assert frame.sw_render(child, *size).children
		source.fill((0, 0, 0, 0))
		frame.tile = True
		assert frame.sw_render(child, *size).children
		frame.tile = False
		active.view = object()
		assert frame.sw_render(child, *size).children


def test_software():
	from types import FunctionType
	from ap_npc.hooks import software

	def surface(size, parent=None, offset=(0, 0)):
		item = NS(get_size=lambda: size, get_abs_offset=lambda: offset)
		item.get_abs_parent = lambda: parent or item
		return item

	def transform(source, target, *args):
		return source, target, args

	result = surface((12, 12))
	padded = surface((8, 8), result, (2, 2))
	edge = surface((8, 8), result, (3, 2))
	api = NS(display=NS(draw=NS(info={"renderer": "gl2"})), write_log=lambda message: None)
	module = NS(self=transform, _renpy=NS(transform=transform))
	pgrender = NS()

	def copy(source, alpha):
		assert source is alpha
		return padded

	pgrender.copy_surface = FunctionType(copy.__code__, vars(pgrender), closure=copy.__closure__)
	with ExitStack() as cleanup:
		software.install(api, cleanup, module, pgrender)
		assert module.self(edge, result, 1)[0] is edge
		api.display.draw.info["renderer"] = "sw"
		assert not software._bordered(result) and not software._bordered(edge)
		assert software._bordered(padded)
		assert module.self(edge, result, 1) == (padded, result, (1,))
		assert module.self(surface((0, 4)), result) is None
		assert module.self(edge, surface((4, 0))) is None
	assert module.self is transform


def test_dialogue():
	pending = []
	callbacks = []

	class Cache(NS):
		def tick(self):
			pending.clear()
			return 1

	original = Cache.tick
	cache = Cache(keep_preloading=True, preload_image=pending.append)
	im = NS(cache=cache, FactorScale=lambda path, scale: (path, scale), Image=lambda path: path)
	config = NS(
		predict_callbacks=callbacks, interact_callbacks=[], overlay_functions=[],
		optimize_texture_bounds=True,
	)
	store = NS(npc_id="npc1", hour=15, persistent=NS(shadow_from_RNPCs=True))
	api = NS(
		config=config, display=NS(im=im, draw=NS(info={"renderer": "gl2"})), store=store, write_log=print,
		get_screen=lambda name: None,
	)
	loading = NS(
		_active_view=None, _active_owner="npc1", _ROOTS=("character/npc/",),
		_world_present=lambda: True,
		_active_sources=("character/npc/a", "character/npc/b", "other", "character/npc/c"),
		_active_missing={"character/npc/b"},
		shadow_predictions=lambda paths, images, hour, ground: [(tuple(paths), hour, ground)],
	)
	with ExitStack() as cleanup:
		sources = NS(_compact_source=lambda path: (None if path.endswith("/c") else path, None))
		dialogue.install(
			api, cleanup, loading, NS(_candidate=lambda image: image), sources, cache_type=Cache
		)
		assert cache.tick() == 1
		assert not config.overlay_functions
		callbacks[0]()
		assert not pending
		store.in_interface_ = "rnpcs_in_interface_"
		callbacks[0]()
		assert pending == [(path, 0.5) for path in dialogue._BUTTON]
		pending.clear()
		store.in_interface_ = None
		loading._active_view = "card"
		config.overlay_functions = []
		assert Cache().tick() == 1 and not pending
		pending.append("previous")
		assert cache.tick() == 1
		early = pending.copy()
		pending.clear()
		api.display.draw.info["renderer"] = "sw"
		cache.tick()
		assert not pending
		callbacks[0]()
		assert early == pending
		assert pending == [(path, 0.5) for path in dialogue._BUTTON] + [
			"character/npc/a", (("character/npc/a", "character/npc/c"), 15, True)
		]
		pending.clear()
		store.npc_id = "npc2"
		callbacks[0]()
		assert len(pending) == 3
		cache.keep_preloading = False
		callbacks[0]()
		assert len(pending) == 3
	assert Cache.tick is original
	assert not callbacks and not config.overlay_functions and not config.interact_callbacks


def test_card_layers():
	class Compact:
		def __init__(self, filename):
			self.filename = filename

	crops = NS(_CompactImage=Compact, _compact_source=lambda path: (path, None))
	loading = NS(
		_active_view="card", _active_owner="npc1", _ROOTS=("first/", "second/"),
		_active_sources=("first/base",), _active_missing={"first/missing"},
		shadow_predictions=lambda *args, **kwargs: ["shadow"],
	)
	cache = NS(time=2, cache={}, keep_preloading=True)
	thumbs = NS(PREBUILT_ROOT="half/", _prebuilt_files={}, _validated_prebuilt={})
	for name in ("layer", "base", "missing", "old", "other", "unchecked", "absent"):
		filename = "half/" + name
		cache.cache[name] = NS(time=1 if name == "old" else 2, what=Compact(filename))
		thumbs._prebuilt_files[filename] = name
		if name != "unchecked":
			root = "second/" if name == "other" else "first/"
			thumbs._validated_prebuilt[name] = dict(file=filename, source=root + name)

	pending = []
	cache.preload_image = pending.append

	def image(path, **properties):
		if path == "gui/textbox.png":
			assert tuple(properties.items()) == (("xalign", 0.5), ("yalign", 1.0))
		else:
			assert not properties
		return path

	im = NS(cache=cache, Image=image, FactorScale=lambda path, scale: None)
	effects = NS(_candidate=lambda image: image)
	api = NS(
		display=NS(im=im, draw=NS(info={"renderer": "gl2"})),
		config=NS(optimize_texture_bounds=True), loadable=lambda path: path != "first/absent",
		store=NS(npc_id="npc1", hour=12, persistent=NS()),
	)
	dialogue._queue(api, loading, effects, crops, thumbs, early=True)
	assert pending == ["first/base"]
	pending.clear()
	dialogue._queue(api, loading, effects, crops, thumbs, early=False)
	assert pending == ["first/base", "first/layer", "gui/textbox.png", "shadow"]
	pending.clear()
	api.display.draw.info["renderer"] = "sw"
	dialogue._queue(api, loading, effects, crops, thumbs, early=False)
	assert pending == ["first/base", "shadow"]
	assert not list(dialogue._card_layers(cache, loading, crops, thumbs, ("first/a", "second/b")))
	path = dialogue._STOCKINGS + "golfs15.png"
	variant = dialogue._STOCKINGS + "for_big_leg/golfs15.png"
	assert dialogue._clothing_variant(api, path) == variant
	assert dialogue._clothing_variant(api, variant) == variant
	custom = dialogue._STOCKINGS + "custom.png"
	assert dialogue._clothing_variant(api, custom) == custom
	api.loadable = lambda name: False
	assert dialogue._clothing_variant(api, path) == path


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


def test_event_roster():
	from ap_npc.hooks import event_roster
	import academy_compat

	class Record(dict):
		pass

	calls = []
	store = NS(
		__renpy__list__=list, __renpy__dict__=dict, range=range,
		persistent=NS(milfs_in_the_game=False, generate_chubby=False),
		number_npc_max=10, procent_npc_generate=100,
		npc1=Record(), npc2=Record(is_this_milf=True), npc3=Record(is_this_chubby=True),
		npc4=lambda: Record(), npc5=None, npc6={"missing": True}, npc7=Record(),
		npc8=Record(broken=True), npc9=Record(), guest={},
		list_for_doesnt_show_RNPCs=["npc1", "npc1", "npc7", "guest"],
		quest_giver_list=["npc1", "npc1", "npc7", "guest", "guest", None, "npc4"],
	)

	def normalize(value):
		calls.append(id(value))
		if value.get("broken"):
			raise ValueError("test")

	def lookup(name):
		calls.append(name)
		if name == "npc6":
			raise KeyError(name)
		return store.npc4()

	store.custom_eval = lookup
	store.normalize_npc_record = normalize
	with ExitStack() as cleanup:
		replace(cleanup, academy_compat, "restore_runtime_functions", lambda current: calls.append("restore"))
		result = event_roster._names(store, Record, lookup)
		assert result == ["npc4", "npc9", "npc1", "npc7", "guest", "npc4"]
		assert calls == [
			"restore", id(store.npc1), id(store.npc2), id(store.npc3),
			"npc4", "npc6", id(store.npc7), id(store.npc8), id(store.npc9),
		]
		del store.list_for_doesnt_show_RNPCs
		store.quest_giver_list = []
		store.procent_npc_generate = 50
		store.persistent.generate_chubby = True
		store.persistent.milfs_in_the_game = True
		assert event_roster._names(store, Record, lookup) == ["npc1", "npc2", "npc3", "npc4"]
		assert store.list_for_doesnt_show_RNPCs == []
		assert event_roster.build(store, NS()) is None

	with ExitStack() as cleanup:
		runtime = {"custom_eval": lookup}
		builtins = {"range": range, "temporary": None}
		replace(cleanup, academy_compat, "_RUNTIME_FUNCTIONS", runtime)
		replace(cleanup, academy_compat, "_BUILTIN_FUNCTIONS", builtins)
		code = academy_compat.restore_runtime_functions.__code__
		assert event_roster._ready(vars(store), academy_compat)
		del store.custom_eval
		store.temporary = 0
		store.range = None
		assert not event_roster._ready(vars(store), academy_compat)
		assert event_roster._names(store, Record, lookup, code) == ["npc1", "npc2", "npc3", "npc4"]
		assert store.custom_eval is lookup and store.range is range
		assert not hasattr(store, "temporary")
		store.temporary = False
		assert not event_roster._ready(vars(store), academy_compat)
		store.temporary = lookup
		assert event_roster._ready(vars(store), academy_compat)
		runtime["other"] = lookup
		assert not event_roster._ready(vars(store), academy_compat)
		event_roster._names(store, Record, lookup, code)
		assert store.other is lookup


def test_roster_batch():
	from ap_npc.hooks import event_roster
	import academy_compat

	writes = []

	class Names(list):
		def extend(self, items):
			writes.append(tuple(items))
			super().extend(items)

		def append(self, item):
			writes.append(item)
			super().append(item)

	store = NS(
		__renpy__list__=Names, __renpy__dict__=dict, range=range,
		persistent=NS(milfs_in_the_game=True, generate_chubby=True),
		number_npc_max=3, procent_npc_generate=100,
		npc1={}, npc2={}, npc3={}, custom_eval=vars,
		list_for_doesnt_show_RNPCs=["npc2"], quest_giver_list=["npc2"],
	)
	with ExitStack() as cleanup:
		replace(cleanup, academy_compat, "restore_runtime_functions", lambda current: None)
		names = event_roster._names(store, dict, vars)
		assert type(names) is Names and names == ["npc1", "npc3", "npc2"]
		assert writes == [("npc1", "npc3"), "npc2"]
		writes.clear()
		store.list_for_doesnt_show_RNPCs = ["npc1", "npc2", "npc2", "npc3"]
		assert event_roster._names(store, dict, vars) == []
		assert not writes


def test_sleep_choice():
	from ap_npc.hooks import events983 as events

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
	evaluated = []
	store.eval = lambda expr: evaluated.append(expr) or False
	for name in ("npc", "npc٣", "npc²", "npc12"):
		setattr(store, name, {"pregnancy_event": 1})
	assert events._select(store, None, events._SLEEP, lambda: ["npc", "npc٣", "npc²", "npc12"]) == "npc12"
	assert draws[-1] == ("npc12",)
	assert len(evaluated) == 3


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


def test_scene_values():
	import academy_time_presentation as scene
	from ap_npc.hooks import save_frames

	builder = object.__new__(scene._Builder)
	builder.sequence_types = (tuple, list)
	builder.mapping_types = (dict,)
	builder.api = NS(display=NS(transform=NS(TransformState=NS)))
	original = scene._Builder.value
	capture = scene.capture
	shared = [1, None, False, 2.5, b"data", "текст"]
	source = {"items": shared, ("a", 1): shared, "nested": {"x": None, "y": 2.0}}
	expected = builder.value(source)
	with ExitStack() as cleanup:
		save_frames.install_values(NS(write_log=lambda message: None), cleanup, scene)
		assert scene._Builder.value is not original
		result = builder.value(source)
		assert result == expected and list(result) == list(source)
		assert result["items"] is not shared and result["items"] is not result[("a", 1)]
		assert result["nested"] is not source["nested"]
		assert builder.value({"x": None}, 39) == {"x": None}
		assert builder.value({}, 40) == {}
		cycle = {}
		cycle["self"] = cycle
		for data, depth in ((cycle, 0), ({"x": None}, 40), ({}, 41)):
			try:
				builder.value(data, depth)
			except scene._Unavailable:
				continue
			raise AssertionError("scene depth")
	assert scene._Builder.value is original and scene.capture is capture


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
		display.draw.info = {"renderer": "sw"}
		frames = save_frames._Frames(api, view, lambda *_: draws.append(now))
		now += 0.030
		frames.step()
		assert draws == [0.05]
		now += 0.015
		frames.step()
		assert draws.pop() == now
		display.draw.info = {"renderer": "gl2"}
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
		assert collected == [0, 1]
		collected.clear()
		assert run(prepare, False) == "record"
		fake_gc.get_count = lambda: (25001, 12, 10)
		assert run(prepare, True) == "record"
		fake_gc.get_threshold = lambda: (0, 10, 10)
		fake_gc.get_count = lambda: (25001, 12, 0)
		assert run(prepare, True) == "record"
		assert not collected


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
	messages.clear()
	with ExitStack() as cleanup:
		replace(cleanup, diagnostics, "_interval", 10)
		replace(cleanup, diagnostics, "_enabled", True)
		replace(cleanup, diagnostics, "time", NS(perf_counter=lambda: instant))
		replace(cleanup, diagnostics, "stats", {"rows": 100})

		def prepare(size):
			diagnostics.stats["rows"] += size

		measure = diagnostics.measure_ui(messages.append, "schedule batch", prepare, counter="rows")
		for instant, size in ((1, 120), (2, 200), (11, 400), (22, 300)):
			measure(size)
	assert len(messages) == 2
	assert "calls=3, rows=720" in messages[0] and "calls=1, rows=300" in messages[1]
	with ExitStack() as cleanup:
		replace(cleanup, diagnostics, "_enabled", False)
		assert diagnostics.measure_ui(messages.append, "UI test", fail) is fail


if __name__ == "__main__":
	test_roster_subscriptions()
	test_stats()
	test_images()
	test_asset_search()
	test_hover()
	test_motion()
	test_software()
	test_software_panels()
	test_dialogue()
	test_card_layers()
	test_serialization()
	test_event_roster()
	test_roster_batch()
	test_sleep_choice()
	test_sleep()
	test_scene_values()
	test_save_frames()
	test_diagnostics()
	print("PASS UI signatures, resources, weak references, toggle and diagnostics")
