"""Поиск записей NPC в корнях сохранения и истории, включая старые форматы."""

import io
import types

from . import containers, save_frames
from .page_order import PageOrder

_BATCH_SIZE = 24


def _attributes(value, pending, audit, native_state):
	# Сериализатор Ren'Py учитывает nosave только для штатного __getstate__.
	try:
		fields = vars(value)
		if audit is not None:
			audit[0] = True
		if native_state is not None and getattr(type(value), "__getstate__", None) is native_state:
			excluded = getattr(value, "nosave", ())
			pending.extend(item for name, item in fields.items() if name not in excluded)
		else:
			pending.extend(fields.values())
	except Exception:
		# Объекты без доступных атрибутов не участвуют в этом обходе.
		pass


def build(records, children=None, scan=None):
	"""Связывает чтение страниц с текущей установкой мода."""
	def walk(renpy, values, audit=None):
		return graph(renpy, values, audit, records, children, scan)

	return walk


def graph(renpy, values, audit=None, records=None, children=None, scan=None):
	"""Обходит граф в порядке игры, сохраняя проверку изменяемых объектов вне rollback."""
	from renpy.rollback import SlottedNoRollback

	ignored = (
		types.ModuleType,
		type,
		types.FunctionType,
		types.BuiltinFunctionType,
		types.MethodType,
		io.IOBase,
		SlottedNoRollback,
	)
	revert = renpy.revertable
	mapping = revert.RevertableDict
	sequence = revert.RevertableList
	group = revert.RevertableSet
	native_state = getattr(
		getattr(getattr(renpy, "object", None), "Object", None), "__getstate__", None
	)
	# Порядок типов закреплён в ffi/history.rs. Переход через ctypes
	# окупается на длинных списках состояний и заполненных словарях.
	scan_types = containers.scan_types(mapping, sequence)
	types_for_scan = scan_types[:-1]
	page_order = PageOrder(records)
	seen = set()
	pending = list(values)
	steps = 0
	while pending:
		if steps % 64 == 0:
			save_frames.checkpoint()
		steps += 1
		if scan and containers.standard_views(records, mapping, sequence):
			mutable = scan(pending, seen, records._pages, scan_types, "id_npc")
			if mutable and audit is not None:
				audit[0] = True
			if not pending:
				break

		value = pending.pop()
		kind = type(value)
		if (
			kind is str
			or kind is int
			or value is None
			or kind is float
			or kind is bool
			or kind is bytes
			or kind is complex
		):
			continue
		# В журнале много пар (имя поля, скаляр). Из них невозможно
		# добраться до анкеты. Подклассы могут иметь собственные атрибуты.
		if kind is tuple and len(value) == 2 and type(value[0]) is str:
			field_type = type(value[1])
			if (
				field_type is str
				or field_type is int
				or value[1] is None
				or field_type is float
				or field_type is bool
				or field_type is bytes
			):
				continue
		identity = id(value)
		if identity in seen:
			continue

		# Штатные контейнеры не требуют проверок абстрактных классов io.IOBase.
		if kind is mapping or kind is dict:
			seen.add(identity)
			if audit is not None and kind is dict:
				audit[0] = True
		elif kind is sequence or kind is group or kind is tuple or kind is frozenset:
			seen.add(identity)
			pending.extend(value)
			continue
		elif kind is list or kind is set:
			seen.add(identity)
			if audit is not None:
				audit[0] = True
			if (
				kind is not list
				or not children
				or len(value) < _BATCH_SIZE
				or not children(value, pending, types_for_scan)
			):
				pending.extend(value)
			continue
		else:
			if isinstance(value, ignored):
				continue
			seen.add(identity)
			if audit is not None and isinstance(value, (dict, list, set)):
				audit[0] = True
			if not isinstance(value, dict):
				if isinstance(value, (list, tuple, set, frozenset)):
					pending.extend(value)
				else:
					_attributes(value, pending, audit, native_state)
				continue

		if "id_npc" in value and "gender_npc" in value:
			yield value
		# После yield запись могла измениться. Читаем логические значения,
		# включая упакованные поля, только при возобновлении обхода.
		if children and dict.__len__(value) >= _BATCH_SIZE:
			plain = kind is dict or (
				kind is mapping
				and records is not None
				and mapping.values is records._child_values_view
				and mapping.__getitem__ is records._getitem
				and mapping.__iter__ is records._iter
				and records._page(value) is None
			)
			if plain and children(value, pending, types_for_scan):
				continue

		if kind is mapping and records is not None:
			# В сжатой части страницы могут быть только скаляры. Штатный
			# обход вложений сохраняет порядок и не распаковывает эти поля.
			if page_order.matches(value):
				pending.extend(dict.values(value))
			else:
				pending.extend(records.child_values(value))
		else:
			pending.extend(value.values())
