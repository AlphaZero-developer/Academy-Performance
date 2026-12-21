"""Прямые записи разрешены только внутри уже зарегистрированной мутации."""

import sys


def _standard(records, runtime, name, hook, base):
	# Порядок установки обёрток зависит от инициализации Ren’Py.
	outer = getattr(records._api.revertable.RevertableDict, name)
	inner = records._originals.get(name)
	if outer is not hook:
		if getattr(outer, "__wrapped__", None) is not hook:
			return False
		wrapper = outer
	else:
		wrapper = inner
		inner = getattr(inner, "__wrapped__", None)
	return (
		getattr(wrapper, "__globals__", None) is vars(runtime)
		and getattr(wrapper, "_academy_distribution_hook", False)
		and getattr(inner, "__wrapped__", None) is base
		and getattr(inner, "__globals__", None) is vars(records._api.revertable)
	)


def writer(runtime):
	records = sys.modules.get("academy_npc_records")
	if (
		not records
		or not records._api
		or not _standard(records, runtime, "__setitem__", records._set, dict.__setitem__)
		or not _standard(records, runtime, "pop", records._pop, dict.pop)
	):
		return lambda npc: False
	cls = records._api.revertable.RevertableDict
	setter, popper = cls.__setitem__, cls.pop

	def registered(npc):
		# После каждого yield могли смениться журнал, страница или обработчик.
		# Без регистрации первый вызов всегда делает снимок штатным путём.
		key = id(npc)
		return (
			type(npc) is cls
			and runtime._suspend
			and key not in runtime._appearance_watches
			and key not in records._pages
			and records._graph_api._legacy_graph_dirty
			and key in records._api.game.log.mutated
			and cls.get is records._get
			and records._originals.get("get") is dict.get
			and cls.__setitem__ is setter
			and cls.pop is popper
		)

	return registered


def release_idle(actor, npc, release, fast):
	# У активной пары есть побочные эффекты у второго участника.
	if fast and type(dict.get(npc, "npc_activity")) is int and dict.get(npc, "npc_activity") == 0:
		dict.__setitem__(npc, "npc_activity", 0)
		dict.pop(npc, "_group_activity_owned", None)
	else:
		release(actor, npc)
