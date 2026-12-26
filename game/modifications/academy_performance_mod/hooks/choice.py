"""Перерисовка фона строки знакомого без повторного запуска взаимодействия."""

import functools

from .. import diagnostics

_SCREEN_FILE = "game/system/modules/npc/npc_interface.rpy"
_IDLE = "gui/npc_interface_new/choice_character/button_idle.png"
_HOVER = "gui/npc_interface_new/choice_character/button_hover.png"
_IDLE_ALPHA = 0.02
_NO_SELECTION = -1


def _row(api, action):
	button = api.display.focus.get_focused()
	location = getattr(button, "_location", None)
	if not location or location[0] != _SCREEN_FILE:
		return None
	if action is not button.hovered and action is not button.unhovered:
		return None
	if type(button.hovered) is not type(action) or type(button.unhovered) is not type(action):
		return None
	if button.unhovered.name != "random" or button.hovered.name != "random":
		return None
	if button.unhovered.value != _NO_SELECTION or type(button.hovered.value) is not int:
		return None

	box = button.child
	if type(box) is not api.display.layout.MultiBox or len(box.children) != 2:
		return None
	return box


def _images(api, backgrounds):
	if not backgrounds:
		im = api.display.im
		backgrounds.extend((api.store.Transform(_IDLE, alpha=_IDLE_ALPHA), im.Image(_HOVER)))
	return backgrounds


def _paint(api, action, backgrounds):
	screen = api.current_screen()
	if screen is None or screen.screen_name != ("choice_character",):
		return False
	box = _row(api, action)
	if box is None:
		return False

	# В 0.984 random управляет только первым изображением строки. Не трогаем
	# текст, маску фокуса, действие выбора и состояние остальных экранов.
	idle, hover = _images(api, backgrounds)
	background = box.children[0]
	if isinstance(background, api.display.transform.Transform):
		child = getattr(background, "child", None)
		if getattr(child, "filename", None) != _IDLE or background.alpha != _IDLE_ALPHA:
			return False
		idle = background
	elif background != hover:
		return False
	if "random" not in screen.scope:
		return False

	screen.scope["random"] = action.value
	box.children[0] = idle if action.value == _NO_SELECTION else hover
	api.display.render.invalidate(box)
	api.display.render.redraw(box, 0)
	return True


def install(api, cleanup):
	"""Подключает локальный путь только для штатного действия Ren'Py 8.6.2."""
	cls = getattr(api.store, "SetScreenVariable", None)
	if not isinstance(cls, type) or "__call__" in vars(cls):
		return
	original = cls.__call__
	code = getattr(original, "__code__", None)
	if code is None or not code.co_filename.endswith("00action_data.rpy"):
		return

	backgrounds = []
	paint = diagnostics.measure_ui(api.write_log, "NPC hover", _paint)

	@functools.wraps(original)
	def dispatch(action):
		if type(action) is cls and action.name == "random":
			try:
				if paint(api, action, backgrounds):
					return None
			except Exception as error:
				diagnostics.warn(api.write_log, "NPC hover fallback", error)
		return original(action)

	def predict():
		# Очередь Ren'Py сама исключает дубликаты и учитывает лимит памяти.
		try:
			if api.get_screen("choice_character") is not None:
				_images(api, backgrounds)[1].predict_one()
		except Exception as error:
			diagnostics.warn(api.write_log, "NPC background", error)

	callbacks = api.config.predict_callbacks

	def restore():
		if predict in callbacks:
			callbacks.remove(predict)
		if cls.__call__ is dispatch:
			del cls.__call__
		backgrounds.clear()

	callbacks.append(predict)
	cls.__call__ = dispatch
	cleanup.callback(restore)
