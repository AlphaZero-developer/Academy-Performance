"""Частота обновления эффектов интерфейса, зависящих от времени показа."""

import functools

from .. import diagnostics
from . import replace

_STANDARD_DELAY = 1.0 / 60.0
_NEXT_FRAME = ("continue", True, 0.0)


def install(api, cleanup, atl, runtime):
	"""Запрашивает следующий кадр только у известных непрерывных эффектов."""
	original = atl.Function.execute
	if getattr(original, "__globals__", None) is not vars(atl):
		return

	effects = (runtime.spinner, runtime.rotation, runtime.pulse, runtime.blink)

	def schedule(result):
		# При выключенных анимациях игра возвращает другую задержку.
		period = api.game.interface.frame_duration
		if period and 0 < period < _STANDARD_DELAY:
			return _NEXT_FRAME
		return result

	schedule = diagnostics.measure_ui(api.write_log, "UI animation", schedule)

	@functools.wraps(original)
	def execute(self, trans, st, state, events):
		result = original(self, trans, st, state, events)
		if type(result[2]) is not float or result[2] != _STANDARD_DELAY:
			return result
		function = self.function
		if type(function) is functools.partial:
			function = function.func

		# Сравниваем по ссылке, чтобы не вызывать __eq__ игровых объектов.
		for effect in effects:
			if function is effect:
				return schedule(result)
		return result

	replace(cleanup, atl.Function, "execute", execute)
