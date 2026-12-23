"""Перепроверка подписок после замены вложенных объектов и rollback."""

import functools
import sys
from collections.abc import Mapping

from .. import diagnostics
from ..bridge.records import _reader
from ..scratch import _local
from . import replace

# Тот же порядок типов задан в ffi/watch.rs.
_DICT_INDEX = 6
_MAX_WATCH_DEPTH = 5


def install_roster(runtime, cleanup, log):
	"""Пропускает скалярные листья при первичной подписке на состав NPC."""
	watch = runtime._watch
	if getattr(watch, "__globals__", None) is not vars(runtime):
		return

	@functools.wraps(watch)
	def subscribe(value, actor, fields=None, depth=0):
		# Вложенные словари часто содержат только числа и строки. Подклассы
		# могут иметь собственные ссылки и должны пройти штатную проверку.
		kind = type(value)
		if value is None or kind is str or kind is int or kind is float:
			return
		if kind is bool or kind is bytes:
			return
		return watch(value, actor, fields, depth)

	replace(cleanup, runtime, "_watch", subscribe)
	roster = diagnostics.measure_ui(log, "NPC roster", runtime.roster)
	if roster is not runtime.roster:
		replace(cleanup, runtime, "roster", roster)


def build(runtime, watched):
	records = sys.modules.get("academy_npc_records")
	if records and records._api:
		classes = records._api.revertable
		keys = (
			"work_of_RNPCs",
			"npc_stats",
			"birthday",
			"appearance",
			None,
			frozenset(("depravity",)),
			classes.RevertableDict,
			classes.RevertableList,
			int,
			float,
			str,
			bool,
			type(None),
			bytes,
		)
	else:
		keys = None

	bind = runtime._bind

	def already_watched(obj, actor, fields):
		entry = runtime._watches.get(id(obj))
		return (
			entry is not None
			and entry[0]() is obj
			and actor in entry[1]
			and (entry[2] is None or entry[2] == fields)
		)

	@functools.wraps(bind)
	def refresh(actor, npc):
		if actor in runtime._club_plain:
			return bind(actor, npc)
		if not already_watched(npc, actor, runtime._FIELDS):
			return bind(actor, npc)
		# На каждом возобновлении проверяем существование подписок и вложенные
		# типы. Смена словаря при rollback автоматически выводит из быстрого пути.
		if (
			keys
			and type(npc) is keys[_DICT_INDEX]
			and type(actor) is str
			and id(npc) not in records._pages
			and watched(npc, actor, keys, runtime._watches, records._pages, runtime._birthday_ids)
		):
			return
		# При обновлении общего списка вне пакета Rust подтверждает только
		# полностью готовые подписки. Все остальные связывает сама игра.
		if not getattr(_local, "active", None):
			return bind(actor, npc)
		read = _reader(npc)
		birthday = read("birthday")
		runtime._birthday_ids.add(id(birthday))
		# Скалярные листья не могут содержать подписок. Проверяем каждую
		# ссылку на вложенный контейнер, включая заменённые при откате.
		for value in (read("work_of_RNPCs"), read("npc_stats"), birthday):
			if type(value) not in scalar:
				ensure_watch(value, actor, 1)
		appearance = read("appearance")
		if not already_watched(appearance, actor, appearance_fields):
			runtime._watch(appearance, actor, appearance_fields)

	scalar = frozenset((type(None), bool, int, float, str, bytes))

	def ensure_watch(value, actor, depth):
		if not already_watched(value, actor, None):
			runtime._watch(value, actor, depth=depth)
			return
		if depth < _MAX_WATCH_DEPTH:
			for child in (
				dict.values(value)
				if isinstance(value, dict) and type(_reader(value)) is type({}.get)
				else value.values()
				if isinstance(value, Mapping)
				else value
			):
				if type(child) not in scalar:
					ensure_watch(child, actor, depth + 1)

	appearance_fields = frozenset(("depravity",))

	return refresh
