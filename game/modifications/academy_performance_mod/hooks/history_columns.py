"""Запись частных списков пар журнала без отдельного номера memo на каждую пару."""

import copyreg
import operator
import pickle
import sys

_MIN_PAIRS = 32
_MAX_ORDERS = 128


class _Pairs:
	def __init__(self, keys, values):
		self.keys = keys
		self.values = values

	def __reduce__(self):
		# В файле остаются только встроенные типы. Общие ссылки значений и
		# ключей по-прежнему проходят через единый Pickler всего снимка.
		return list, (zip(self.keys, self.values),)


def _order(keys, orders):
	# Нельзя объединять равные строки от разных владельцев. Повторный
	# список ключей допустим только при совпадении всех ссылок по порядку.
	size = len(keys)
	known = orders.get(size)
	if known is not None and all(map(operator.is_, keys, known)):
		return known
	if known is not None or len(orders) < _MAX_ORDERS:
		orders[size] = keys
	return keys


def _pack(rows, split, orders):
	result = None
	for index in range(len(rows)):
		row = rows[index]
		# У каждой строки один владелец, локальная переменная и аргумент
		# getrefcount. Общие строки, состояния и пары оставляем как есть.
		references = 3 if result is None else 4
		if type(row) is not tuple or len(row) != 2 or sys.getrefcount(row) != references:
			continue
		state = row[1]
		if type(state) is not list or len(state) < _MIN_PAIRS or sys.getrefcount(state) != 3:
			continue
		keys = []
		values = []
		if split(state, keys, values, tuple, str) != 1:
			continue
		if result is None:
			result = rows.copy()
		result[index] = row[0], _Pairs(_order(keys, orders), values)
	return result


def register(table, entry, base, split):
	"""Добавляет редукцию только для исходного Rollback и Object.__getstate__."""
	if (
		not hasattr(sys, "getrefcount")
		or entry in copyreg.dispatch_table
		or entry.__getstate__ is not base.__getstate__
		or entry.__reduce__ is not object.__reduce__
		or entry.__reduce_ex__ is not object.__reduce_ex__
	):
		return

	orders = {}

	def reduce_entry(value):
		reduction = value.__reduce_ex__(pickle.HIGHEST_PROTOCOL)
		fields = reduction[2]
		rows = fields.get("objects")
		# Ссылки из записи, штатной копии __getstate__, rows и getrefcount.
		if type(rows) is list and sys.getrefcount(rows) == 4:
			packed = _pack(rows, split, orders)
			if packed is not None:
				fields["objects"] = packed
		return reduction

	table[entry] = reduce_entry


def split(rows, keys, values, pair_type, key_type):
	for pair in rows:
		if (type(pair) is not pair_type or len(pair) != 2 or type(pair[0]) is not key_type
				or sys.getrefcount(pair) != 3):
			return False
		keys.append(pair[0])
		values.append(pair[1])
	return True
