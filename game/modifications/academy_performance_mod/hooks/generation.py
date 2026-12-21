"""Подстановка имён в биографиях на время создания одной популяции."""

import re
import sys
import time
from contextlib import ExitStack, contextmanager

from .. import diagnostics
from . import replace

_STORY = "system_of_biography_with_generate.rpy"
_SIMPLE_FIELD = re.compile(r"\{\w+\}")


def _template(format_text, owner, text):
	# Перевод может использовать {{name}}, !r или ширину поля. В таких
	# строках границы подстановки определяет только штатный форматтер.
	literal = _SIMPLE_FIELD.sub("", text)
	if "{" in literal or "}" in literal:
		return None
	return tuple(format_text(owner, part, "") for part in text.split("{name}"))


def _formatter(store, story, original, cache):
	preferences = store._preferences
	kind = store.GenderText

	def render(self, text, name="[name_npc_editor]"):
		if (
			type(self) is not kind
			or type(text) is not str
			or type(name) is not str
			or sys._getframe(1).f_code is not story
		):
			return original(self, text, name)

		key = (preferences.language, self.gender, text)
		if key not in cache:
			cache[key] = _template(original, self, text)
		parts = cache[key]
		if parts is None:
			return original(self, text, name)
		return name.join(parts)

	return render


def _stock(fn, line):
	code = getattr(fn, "__code__", None)
	return code is not None and code.co_filename.endswith(_STORY) and code.co_firstlineno == line


def install(store, api, cleanup):
	"""Ограничивает кэш штатной генерацией. Сторонние форматтеры не заменяет."""
	# Импорт игры находится в init 1000, регистрация мода в init 999.
	try:
		import academy_npc_generation as module
	except ImportError:
		return
	if not hasattr(store, "GenderText"):
		return
	progress = module.progress
	if getattr(progress, "__module__", None) != module.__name__:
		return

	@contextmanager
	def population(*args, **kwargs):
		kind = getattr(store, "GenderText", None)
		story = getattr(store, "npc_childhood_story", None)
		fields = getattr(store, "_GenderFormatMap", None)
		with progress(*args, **kwargs) as counter, ExitStack() as scope:
			if (
				_stock(story, 252)
				and _stock(getattr(kind, "__init__", None), 13)
				and _stock(getattr(kind, "t", None), 118)
				and _stock(getattr(kind, "format", None), 189)
				and _stock(getattr(fields, "__missing__", None), 9)
			):
				cache = {}
				render = _formatter(store, story.__code__, kind.format, cache)
				replace(scope, kind, "format", render)
				if diagnostics._enabled:
					started = time.perf_counter()
				completed = False
				try:
					yield counter
					completed = True
				finally:
					if diagnostics._enabled:
						diagnostics.stats["biography_templates"] += len(cache)
						elapsed = time.perf_counter() - started
						diagnostics._write(
							api.write_log,
							f"population: count={counter.count}, templates={len(cache)}, "
							f"ms={elapsed * 1000:.2f}, complete={completed}",
						)
					cache.clear()
			else:
				yield counter

	replace(cleanup, module, "progress", population)
