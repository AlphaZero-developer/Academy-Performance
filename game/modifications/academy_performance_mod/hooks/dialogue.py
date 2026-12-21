"""Подготовка текстур разговора в штатной очереди Ren'Py."""

from .. import diagnostics

_BUTTON = ("gui/textbox/bio_shadow.png", "gui/textbox/bio_idle.png", "gui/textbox/bio_hover.png")


def _queue(api, loading, effects):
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
	paths = (
		path for path in loading._active_sources
		if path not in loading._active_missing and path.startswith(loading._ROOTS)
	)
	ground = bool(getattr(api.store.persistent, "shadow_from_RNPCs", False))
	for shadow in loading.shadow_predictions(paths, im, api.store.hour, ground=ground):
		compact = effects._candidate(shadow)
		if compact is not None:
			im.cache.preload_image(compact)


def install(api, cleanup, loading, effects):
	"""Прогревает диалог при выборе NPC, без добавления объектов в store."""
	callbacks = api.config.predict_callbacks
	queue = diagnostics.measure_ui(api.write_log, "dialogue preload", _queue)

	def predict():
		try:
			# Вкладка встроена в экран локации. Прогреваем кнопку уже на
			# списке, чтобы масштабирование не конкурировало с показом карточки.
			selected = getattr(api.store, "in_interface_", None) == "rnpcs_in_interface_"
			if loading._active_view == "card" or (selected and loading._world_present()):
				queue(api, loading, effects)
		except Exception as error:
			diagnostics.warn(api.write_log, "dialogue prediction", error)

	def remove():
		if predict in callbacks:
			callbacks.remove(predict)

	callbacks.append(predict)
	cleanup.callback(remove)
