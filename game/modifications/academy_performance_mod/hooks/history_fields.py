"""Временные копии полей внешности для истории сохранения."""

import copy
import copyreg
import sys

_SCALARS = (str, bytes, int, float, bool, complex, type(None))
_MIN_FIELDS = 24
# copy.deepcopy в CPython 3.12 запрашивает четвёртый протокол редукции.
_COPY_PROTOCOL = 4


def _standard_method(method, expected, runtime):
	if method is expected:
		return True
	return (
		getattr(method, "__globals__", None) is vars(runtime)
		and getattr(method, "__wrapped__", None) is expected
	)


def _flat_copy(value, mapping, records):
	# Вложенные словари характеристик могут содержать сотни скаляров.
	# Упакованные страницы и сторонние обработчики остаются на deepcopy.
	if dict.__len__(value) < _MIN_FIELDS or records._page(value) is not None:
		return None
	runtime = sys.modules.get("academy_distribution_runtime")
	if (
		runtime is None
		or mapping in copyreg.dispatch_table
		or mapping.items is not records._snapshot_items_view
		or mapping.values is not records._child_values_view
		or mapping.__iter__ is not records._iter
		or mapping.__getitem__ is not records._getitem
		or mapping.__reduce_ex__ is not records._reduce
		or hasattr(mapping, "__deepcopy__")
		or not _standard_method(mapping.update, records._update, runtime)
		or not _standard_method(mapping.__setitem__, records._set, runtime)
		or "id_npc" in value
		or vars(value)
	):
		return None
	# В таблицах внешности преобладают именованные флаги. Для них достаточно
	# двух точных проверок. Копируем только после проверки штатной редукции.
	for key, item in dict.items(value):
		if type(key) is not str and type(key) not in _SCALARS:
			return None
		if type(item) is not bool and type(item) not in _SCALARS:
			return None

	# Повторяем создание объекта в deepcopy без вызова __init__, который
	# пометил бы копию как новую в log.mutated. Первую мутацию регистрирует
	# штатный update. Никогда не объединяем записи в наблюдаемый объект.
	reduction = value.__reduce_ex__(_COPY_PROTOCOL)
	if type(reduction) is not tuple or len(reduction) != 5:
		return None
	factory, args, state, sequence, _ = reduction
	if (
		factory is not copyreg.__newobj__
		or args != (mapping,)
		or state is not None
		or sequence is not None
	):
		return None
	result = factory(*args)
	if id(result) in runtime._watches or id(result) in runtime._appearance_watches:
		return None
	# update с RevertableDict проходит через _getitem для каждого ключа.
	# После проверки страницы и скаляров можно передать обычный словарь.
	result.update(dict(dict.items(value)))
	return result


def _empty_list(value, sequence):
	# Для пустого списка deepcopy вызывает __new__ без __init__ и без
	# append. Обычный конструктор зарегистрировал бы объект в log.mutated.
	if (
		list.__len__(value)
		or sequence.__new__ is not list.__new__
		or sequence.__iter__ is not list.__iter__
		or sequence.__reduce__ is not list.__reduce__
		or sequence.__reduce_ex__ is not list.__reduce_ex__
		or sequence.__getstate__ is not object.__getstate__
		or sequence.__getattribute__ is not list.__getattribute__
		or sequence in copyreg.dispatch_table
		or sequence in copy._deepcopy_dispatch
		or hasattr(sequence, "__deepcopy__")
		or hasattr(sequence, "__getattr__")
		or hasattr(sequence, "__getnewargs__")
		or hasattr(sequence, "__getnewargs_ex__")
		or object.__getstate__(value) is not None
	):
		return None
	return list.__new__(sequence)


def defaults(items, mapping=None, records=None, sequence=None):
	"""Сохраняет общие ссылки одного источника и независимость от живой анкеты."""
	memo = {}
	fields = {}
	for key, item in items:
		if type(item) in _SCALARS:
			fields[key] = item
			continue
		identity = id(item)
		if identity not in memo and type(item) is sequence:
			clone = _empty_list(item, sequence)
			if clone is not None:
				fields[key] = memo[identity] = clone
				continue
		if identity not in memo and type(item) is mapping:
			clone = _flat_copy(item, mapping, records)
			if clone is not None:
				memo[identity] = clone
		fields[key] = copy.deepcopy(item, memo)
	return fields
