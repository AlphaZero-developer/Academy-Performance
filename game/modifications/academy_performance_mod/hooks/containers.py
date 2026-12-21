"""Общий контракт контейнеров для двух обходов истории под GIL."""


def scan_types(mapping, sequence):
	"""Порядок совпадает с Containers::read в ffi/history.rs."""
	return (list, dict, mapping, tuple, str, int, float, bool, bytes, complex, type(None), sequence)


def standard_views(records, mapping, sequence):
	"""Проверяет доступ к физическим элементам без сторонних представлений."""
	# После yield или обращения к нестандартному объекту методы могли измениться.
	# DLL обходит только контейнеры с обычным порядком чтения без обратных вызовов.
	return (
		records is not None
		and type(records._pages) is dict
		and issubclass(mapping, dict)
		and issubclass(sequence, list)
		and sequence.__iter__ is list.__iter__
		and sequence.__len__ is list.__len__
		and mapping.__contains__ is records._contains
		and mapping.values is records._child_values_view
		and mapping.__iter__ is records._iter
		and mapping.__getitem__ is records._getitem
		and records._originals.get("__contains__") is dict.__contains__
		and records._originals.get("values") is dict.values
	)


def standard_rollback(records, mapping, sequence):
	"""Исключает классы с дополнительными правилами обхода или чтения атрибутов."""
	return (
		standard_views(records, mapping, sequence)
		and mapping.__len__ is records._len
		and records._originals.get("__len__") is dict.__len__
		and records._originals.get("__iter__") is dict.__iter__
		and mapping.__getattribute__ is dict.__getattribute__
		and sequence.__getattribute__ is list.__getattribute__
		and not hasattr(sequence, "values")
		and not hasattr(mapping, "__getattr__")
		and not hasattr(sequence, "__getattr__")
		and not hasattr(mapping, "nosave")
		and not hasattr(sequence, "nosave")
	)
