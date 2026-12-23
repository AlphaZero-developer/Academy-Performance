"""Подбор участников события без повторного разбора имён вида npc123."""

import hashlib
import marshal
from collections.abc import Mapping
from types import FunctionType

from .. import diagnostics
from ..bridge.records import _reader

_LIST = "9e7b5d6b0823c4d3c62894f21d336df667c037473e69279d999005a508e98454"
_LOOKUP = "a1931a6f3ada5adf603ef8240980c428a67f4dadd0530e903def0cf6b2bea823"
_RESTORE = "80cbbe20bdd139033659b06da82719b79a424afc82572b2ffab237cdcf1dc6c4"


def _known(method, namespace, digest):
	if type(method) is not FunctionType or method.__globals__ is not namespace:
		return False
	try:
		return hashlib.sha256(marshal.dumps(method.__code__)).hexdigest() == digest
	except (TypeError, ValueError, OverflowError):
		return False


def _ready(namespace, compat):
	# Набор функций меняется при загрузке. Проверяем его заново, а при
	# первом пропуске отдаём всё восстановление штатному обработчику.
	runtime = compat._RUNTIME_FUNCTIONS
	builtins = compat._BUILTIN_FUNCTIONS
	if type(runtime) is not dict or type(builtins) is not dict or type(namespace).get is not dict.get:
		return False
	if not all(map(callable, map(namespace.get, runtime))):
		return False
	for name in builtins:
		if name in namespace and not callable(namespace[name]):
			return False
	return True


def _names(store, mapping, lookup, restore_code=None):
	import academy_compat

	namespace = vars(store)
	restore = academy_compat.restore_runtime_functions
	if (
		restore_code is None or type(restore) is not FunctionType
		or restore.__code__ is not restore_code
		or restore.__globals__ is not vars(academy_compat)
		or not _ready(namespace, academy_compat)
	):
		restore(store)
	if "list_for_doesnt_show_RNPCs" not in namespace:
		store.list_for_doesnt_show_RNPCs = store.__renpy__list__([])
	hidden = store.__renpy__dict__({})
	for name in store.list_for_doesnt_show_RNPCs:
		hidden[name] = hidden.get(name, 0) + 1

	# Счётчик создаётся на один вызов и не передаётся обработчикам NPC.
	# Способ чтения выбираем один раз. Списание остаётся мутацией Ren'Py.
	remaining = _reader(hidden) if type(hidden) is mapping else hidden.get

	def visible_name(name):
		if not remaining(name, 0):
			return True
		hidden[name] -= 1
		return False

	names = store.__renpy__list__([])
	visible = []
	limit = int(float(store.number_npc_max + 1) * float(store.procent_npc_generate * 0.01))
	# Штатный range создаёт RevertableList и участвует в учёте rollback.
	for number in store.range(1, limit):
		name = "npc" + str(number)
		value = namespace.get(name)
		direct = type(value) is mapping and store.custom_eval is lookup and not callable(value)
		if not direct and not isinstance(value, Mapping) and not callable(value):
			continue
		try:
			# Имя уже построено из целого числа. Штатный custom_eval для
			# такой записи читает её из store и вызывает нормализацию на месте.
			if direct:
				normalize = namespace.get("normalize_npc_record")
				if callable(normalize):
					normalize(value)
			else:
				value = store.custom_eval(name)
		except (KeyError, TypeError, ValueError):
			continue
		if not direct and not isinstance(value, Mapping):
			continue

		if not store.persistent.milfs_in_the_game and value.get("is_this_milf", False):
			continue
		if not store.persistent.generate_chubby and value.get("is_this_chubby", False):
			continue
		if visible_name(name):
			visible.append(name)

	# До возврата результат доступен только здесь. Штатный extend регистрирует
	# изменение в Ren'Py и передаёт каждую строку обработчику графа игры.
	if visible:
		names.extend(visible)

	# Скрытие расходуется по одному вхождению. Один и тот же NPC может
	# встретиться в основной группе и ещё раз в списке заданий.
	for name in namespace.get("quest_giver_list", ()):
		value = namespace.get(name) if isinstance(name, str) else None
		if not isinstance(value, Mapping) and not callable(value):
			continue
		if visible_name(name):
			names.append(name)
	return names


def build(store, api):
	"""Возвращает поставщик списка без аргументов только для штатной версии игры."""
	namespace = vars(store)
	original = namespace.get("all_npc_list")
	lookup = namespace.get("custom_eval")
	if not _known(original, namespace, _LIST) or not _known(lookup, namespace, _LOOKUP):
		return None
	defaults = original.__defaults__
	if defaults is None or len(defaults) != 3:
		return None
	if defaults[0] is not False or defaults[1] is not False or defaults[2] is not True:
		return None
	import academy_compat

	restore = academy_compat.restore_runtime_functions
	restore_code = restore.__code__ if _known(restore, vars(academy_compat), _RESTORE) else None
	mapping = api.revertable.RevertableDict
	read = diagnostics.measure_ui(api.write_log, "event roster", _names)
	list_code = original.__code__
	lookup_code = lookup.__code__

	def roster():
		if (
			namespace.get("all_npc_list") is not original
			or namespace.get("custom_eval") is not lookup
			or original.__code__ is not list_code
			or lookup.__code__ is not lookup_code
			or namespace.get("store") is not store
			or namespace.get("Mapping") is not Mapping
			or namespace.get("range") is not api.revertable.revertable_range
			or namespace.get("str", str) is not str
			or namespace.get("int", int) is not int
			or namespace.get("float", float) is not float
			or namespace.get("getattr", getattr) is not getattr
			or namespace.get("hasattr", hasattr) is not hasattr
			or namespace.get("isinstance", isinstance) is not isinstance
			or namespace.get("callable", callable) is not callable
			or original.__defaults__ is not defaults
		):
			return store.all_npc_list()
		return read(store, mapping, lookup, restore_code)

	return roster
