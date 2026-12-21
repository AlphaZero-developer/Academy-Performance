"""Поиск геометрии штатных спрайтов без повторного разбора относительных путей."""

import functools
import weakref

from . import replace

_LAYERS = ("character/npc/new/", "character/npc/npc_m/")
_SUPPORTED = ("gui/",) + _LAYERS


def _metadata(crops):
	original = crops.metadata
	normalize = functools.lru_cache(maxsize=2048)(crops._path_key)
	loader = crops._renpy.loader

	@functools.wraps(original)
	def lookup(path):
		# Абсолютные и генерируемые пути требуют живой проверки каталога и sidecar.
		if type(path) is not str or len(path) > 256 or not path.startswith(_SUPPORTED):
			return original(path)
		if ":" in path or "\\" in path:
			return original(path)
		key = normalize(path)
		if key is None:
			return None
		if key.startswith(_LAYERS):
			# Штатные слои внешности адресуются напрямую по ключу атласа.
			# Неизвестный путь могут обслуживать резолверы стороннего мода.
			record = crops._generated.get(key) or crops._images.get(key)
			return record if record is not None else original(path)
		# Проверяем порядок поиска при каждом вызове. Перевод или мод может
		# подменить файл без изменения его имени в Screen Language.
		for prefix in loader.get_prefixes(directory="images"):
			selected = prefix + path
			if loader.loadable_core(selected):
				if prefix:
					return original(path)
				return crops._generated.get(key) or crops._images.get(key)
		return original(path)

	return lookup


def _remember(im, known, key, compact):
	# После включения на ходу текстура часто уже загружена. Тогда Ren'Py
	# не сохранит новый объект и слабая ссылка на него сразу исчезнет.
	try:
		entry = im.cache.cache.get(compact)
		if entry is not None and type(entry.what) is type(compact):
			compact = entry.what
		known[key] = compact
	except TypeError:
		# Нестандартный дескриптор остаётся на штатном пути без кэширования.
		pass
	return compact


def _predictor(api, crops, effects, cls):
	im = api.display.im
	original = cls.predict_one
	plain = cls is im.Image
	# Только слабые ссылки. Освобождение текстуры остаётся за кэшем игры.
	known = weakref.WeakValueDictionary()

	@functools.wraps(original)
	def predict(source):
		if plain:
			if type(source) is not im.Image or source.get_oversampled_image() is not source:
				return original(source)
			image = source
		elif type(source) is im.Rotozoom and type(source.image) is im.Image:
			image = source.image
		else:
			return original(source)

		if (
			not source.cache or not source.optimize_bounds or not api.config.optimize_texture_bounds
			or type(image.filename) is not str or not image.filename.startswith(_SUPPORTED)
		):
			return original(source)
		record = crops.metadata(image.filename)
		if record is None:
			return original(source)

		# В ключ входят те же поля, что и в CompactImage / CompactEffect.
		# Угол, масштаб и имя исходника уже входят в identity манипулятора.
		key = (
			source.identity, image.filename, record["size"], record["crop"], record.get("sha256"),
			tuple(record.get("transparent_fill", (0, 0, 0, 0))), api.config.expand_texture_bounds,
			source.get_oversample(), source.mipmap, source.rle,
		)
		try:
			compact = known.get(key)
		except TypeError:
			return original(source)
		if compact is None:
			if plain:
				compact = crops._CompactImage(source, record)
			else:
				compact = effects._CompactEffect(source)
			compact = _remember(im, known, key, compact)
		api.display.predict.image(compact)

	predict._ap_sprites = True
	return predict


def install(api, cleanup, crops, effects):
	"""Устанавливает перехваты штатных спрайтов. Возвращает False при конфликте."""
	if getattr(crops, "_renpy", None) is None or effects._renpy is not crops._renpy:
		return False
	im = api.display.im
	if (
		getattr(crops.metadata, "__globals__", None) is not vars(crops)
		or im.Image.predict_one is not crops._predict_one
		or im.ImageBase.predict_one is not effects._predict_one
	):
		return False

	replace(cleanup, crops, "metadata", _metadata(crops))
	for cls in (im.Image, im.ImageBase):
		replace(cleanup, cls, "predict_one", _predictor(api, crops, effects, cls))
	return True
