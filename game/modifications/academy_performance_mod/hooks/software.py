"""Подготовка поверхностей для программного масштабирования Ren'Py 8.4.1."""

import functools

from .. import diagnostics
from . import replace, save_frames


def _transparent(source):
	# Учитываем даже едва заметные пиксели. Для поверхностей без обычного
	# альфа-канала способ смешивания оставляем на усмотрение Ren'Py.
	width, height = source.get_size()
	if not 0 < width * height <= 65536:
		return False
	if (
		source.get_bytesize() != 4 or source.get_masks()[3] != 0xff000000
		or (type(source).__module__ != "renpy.pygame.surface"
			and (source.get_colorkey() is not None or source.get_alpha() != 255))
	):
		return False
	return source.get_bounding_rect(1).width == 0


def install_frames(api, cleanup, images):
	"""Сохраняет размеры и зависимости прозрачной рамки в отделённой сцене SW."""
	original = images.Frame.sw_render
	if getattr(original, "__globals__", None) is not vars(images):
		return

	def render(frame, child, size):
		try:
			empty = _transparent(child.render_to_texture(True))
		except Exception as error:
			diagnostics.warn(api.write_log, "software panel source", error)
			empty = False
		if not empty:
			return original(frame, child, *size)

		# Растяжение полностью прозрачного изображения не добавляет пикселей.
		result = api.display.render.Render(*size[:2])
		result.depends_on(child)
		return result

	measured = diagnostics.measure_ui(api.write_log, "software panel", render)

	@functools.wraps(original)
	def panel(frame, child, *size):
		active = save_frames._active.get()
		if (
			active is None or active.view is not None
			or type(frame) is not images.Frame or frame.tile is not False
			or len(size) != 6 or min(size[:2]) <= 0
		):
			return original(frame, child, *size)
		return measured(frame, child, size)

	replace(cleanup, images.Frame, "sw_render", panel)


def _bordered(source):
	# pgrender.surface оставляет по два пикселя с каждой стороны.
	# У поверхности из загрузчика и у её срезов этого запаса может не быть.
	parent = source.get_abs_parent()
	if parent is source:
		return False
	x, y = source.get_abs_offset()
	width, height = source.get_size()
	outer_width, outer_height = parent.get_size()
	return x >= 2 and y >= 2 and x + width + 2 <= outer_width and y + height + 2 <= outer_height


def install(api, cleanup, module, pgrender):
	"""Передаёт штатному transform копию с рамкой только при отрисовке SW."""
	original = module.self
	if original is not module._renpy.transform:
		return
	if getattr(pgrender.copy_surface, "__globals__", None) is not vars(pgrender):
		return
	copy = diagnostics.measure_ui(api.write_log, "software surface", pgrender.copy_surface)

	@functools.wraps(original)
	def transform(source, target, *args):
		if api.display.draw.info.get("renderer") == "sw":
			if min(source.get_size()) == 0 or min(target.get_size()) == 0:
				return
			if not _bordered(source):
				source = copy(source, source)
		return original(source, target, *args)

	replace(cleanup, module, "self", transform)
