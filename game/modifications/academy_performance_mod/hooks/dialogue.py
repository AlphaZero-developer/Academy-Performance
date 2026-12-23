"""Подготовка текстур разговора в штатной очереди Ren'Py."""

import functools

from .. import diagnostics
from . import replace

_BUTTON = ("gui/textbox/bio_shadow.png", "gui/textbox/bio_idle.png", "gui/textbox/bio_hover.png")
_STOCKINGS = "character/npc/new/clothes/stockings/"


def _card_layers(cache, loading, crops, thumbnails, paths):
	# Часть путей экран вычисляет во время отрисовки. Берём только уже
	# проверенные миниатюры текущего взаимодействия из каталога персонажа.
	roots = tuple(root for root in loading._ROOTS if any(path.startswith(root) for path in paths))
	if len(roots) != 1:
		return
	seen = set(paths)
	for entry in tuple(cache.cache.values()):
		if entry.time != cache.time or type(entry.what) is not crops._CompactImage:
			continue
		name = entry.what.filename
		if type(name) is not str or not name.startswith(thumbnails.PREBUILT_ROOT):
			continue
		key = thumbnails._prebuilt_files.get(name)
		record = thumbnails._validated_prebuilt.get(key)
		if not record or record["file"] != name:
			continue
		path = record["source"]
		if path.startswith(roots) and path not in seen and path not in loading._active_missing:
			seen.add(path)
			yield path


def _preload(im, crops, path, **properties):
	compact, _ = crops._compact_source(im.Image(path, **properties))
	if compact is not None:
		im.cache.preload_image(compact)


def _clothing_variant(api, path):
	# В 0.983 path_of_golf выбирает подкаталог уже в экране разговора.
	# Не вызываем экран и его проверки, которые могут изменить состояние NPC.
	name = path.removeprefix(_STOCKINGS)
	if not name.startswith("golfs") or not name.endswith(".png") or not name[5:-4].isdecimal():
		return path
	variant = _STOCKINGS + "for_big_leg/" + name
	return variant if api.loadable(variant) else path


def _queue(api, loading, effects, crops, thumbnails, early):
	im = api.display.im
	if not im.cache.keep_preloading or not api.config.optimize_texture_bounds:
		return

	# Вызов predict_one вне фазы prediction может синхронно загрузить текстуру.
	# Передаём в очередь тот же компактный дескриптор, что использует render.
	for path in _BUTTON:
		compact = effects._candidate(im.FactorScale(path, 0.5))
		if compact is not None:
			im.cache.preload_image(compact)

	if loading._active_view != "card" or loading._active_owner != api.store.npc_id:
		return
	paths = tuple(
		path for path in loading._active_sources
		if path not in loading._active_missing and path.startswith(loading._ROOTS)
	)
	# Карточка использует миниатюры, а для разговора нужны исходные слои.
	# Загружаем их до размытия теней через ту же очередь и с той же
	# обрезкой, что используются при отрисовке выбранного персонажа.
	for path in paths:
		if path.startswith(_STOCKINGS) and api.display.draw.info.get("renderer") == "gl2":
			path = _clothing_variant(api, path)
		_preload(im, crops, path)

	if thumbnails is not None and api.display.draw.info.get("renderer") == "gl2":
		# Размытие надолго занимает поток загрузки. До первого показа
		# карточки оставляем очередь свободной для её динамических слоёв.
		if early:
			return
		for path in _card_layers(im.cache, loading, crops, thumbnails, paths):
			if api.loadable(path):
				_preload(im, crops, path)
		if api.loadable("gui/textbox.png"):
			# Ren'Py включает выравнивание штатного окна в ключ текстуры.
			_preload(im, crops, "gui/textbox.png", xalign=0.5, yalign=1.0)

	ground = bool(getattr(api.store.persistent, "shadow_from_RNPCs", False))
	for shadow in loading.shadow_predictions(paths, im, api.store.hour, ground=ground):
		compact = effects._candidate(shadow)
		if compact is not None:
			im.cache.preload_image(compact)


def install(api, cleanup, loading, effects, crops, thumbnails=None, cache_type=None):
	"""Прогревает диалог при выборе NPC, без добавления объектов в store."""
	callbacks = api.config.predict_callbacks
	queue = diagnostics.measure_ui(api.write_log, "dialogue preload", _queue)

	def predict(early=False):
		try:
			# Вкладка встроена в экран локации. Прогреваем кнопку уже на
			# списке, чтобы масштабирование не конкурировало с показом карточки.
			selected = getattr(api.store, "in_interface_", None) == "rnpcs_in_interface_"
			if loading._active_view == "card" or (selected and loading._world_present()):
				queue(api, loading, effects, crops, thumbnails, early)
		except Exception as error:
			diagnostics.warn(api.write_log, "dialogue prediction", error)

	def remove():
		if predict in callbacks:
			callbacks.remove(predict)

	callbacks.append(predict)
	cleanup.callback(remove)

	if cache_type is None:
		return
	tick = cache_type.tick

	@functools.wraps(tick)
	def start_card(cache):
		# Игра заменяет список overlay при загрузке, а при сне проверяет
		# состав этого списка. Ставим слои сразу после очистки очереди Ren'Py.
		result = tick(cache)
		if cache is api.display.im.cache and loading._active_view == "card":
			if api.display.draw.info.get("renderer") == "gl2":
				predict(early=True)
		return result

	replace(cleanup, cache_type, "tick", start_card)
