"""Сжатие готового снимка без блокировки системной очереди окна."""

import io
import threading
from types import SimpleNamespace

from .. import diagnostics
from .window import PUMP_INTERVAL_SECONDS

# Для маленьких записей создание потока дороже возможной паузы.
_MIN_LOG_BYTES = 4 * 1024 * 1024


def _payload(record, signatures):
	version = getattr(record._renpy, "version_string", None)
	if type(version) is not str or type(record.log) is not bytes:
		return None
	if len(record.log) < _MIN_LOG_BYTES:
		return None
	if record.screenshot is not None and type(record.screenshot) is not bytes:
		return None
	if any(type(item) not in (str, bytes) for item in (signatures, record.extra_info, record.json)):
		return None
	# Объекты движка и данные отката в поток не передаём. bytes не копируются.
	return SimpleNamespace(
		_renpy=SimpleNamespace(version_string=version),
		log=record.log,
		json=record.json,
		screenshot=record.screenshot,
		extra_info=record.extra_info,
	)


def build(api, original):
	"""Возвращает синхронный адаптер. Подпись и замена файла остаются в коде игры."""
	if getattr(api, "emscripten", False):
		return original
	main = threading.main_thread()
	pump = api.display.core.pygame.event.pump

	def write(record, filename, level, signatures):
		# Автосохранение уже выполняется рабочим потоком игры.
		if threading.current_thread() is not main or type(filename) is not io.BytesIO:
			return original(record, filename, level, signatures)
		data = _payload(record, signatures)
		if data is None:
			return original(record, filename, level, signatures)

		errors = []

		def compress():
			try:
				original(data, filename, level, signatures)
			except BaseException as error:
				errors.append(error)

		worker = threading.Thread(target=compress, name="Academy ZIP")
		try:
			worker.start()
		except RuntimeError as error:
			diagnostics.warn(api.write_log, "compression thread", error)
			return original(record, filename, level, signatures)

		try:
			while worker.is_alive():
				worker.join(PUMP_INTERVAL_SECONDS)
				if worker.is_alive():
					pump()
		except Exception as error:
			diagnostics.warn(api.write_log, "compression pump", error)
		finally:
			# Никогда не передаём незаконченный буфер в запись на диск.
			worker.join()
		if errors:
			raise errors[0]
		if diagnostics._enabled:
			diagnostics.stats["compressed_logs"] += 1

	return write
