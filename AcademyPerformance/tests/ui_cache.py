"""Сверка ключей UI с кодом игры 0.983 без загрузки DLL и создания окна."""

import functools
import gc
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
from ap_npc.hooks import assets, attributes, choice, interface, motion, sprites, replace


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
	test_diagnostics()
	print("PASS UI signatures, resources, weak references, toggle and diagnostics")
