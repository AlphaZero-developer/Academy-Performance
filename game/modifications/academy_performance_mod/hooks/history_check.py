"""Проверка полей внешности в переносимом снимке Academy Life 0.983."""

import hashlib
import marshal
from collections.abc import Mapping
from types import FunctionType

# Код _npc_needs_restore в School.exe 0.983, включая оба генератора.
# У другой сборки Ren'Py или изменённого скрипта остаётся исходная проверка.
_CHECK = "fbd60b51ec647cec129d56763a8ffa0829cb56003301f24f6ee3a64d215e9fc2"
_FEMALE = 2


def select(original, mapping, records):
	"""Возвращает локальную проверку только для штатного кода и представлений."""
	if type(original) is not FunctionType or original.__name__ != "_npc_needs_restore":
		return original
	try:
		digest = hashlib.sha256(marshal.dumps(original.__code__)).hexdigest()
	except (TypeError, ValueError, OverflowError):
		return original

	namespace = original.__globals__
	if (
		namespace.get("Mapping") is not Mapping
		or namespace.get("isinstance", isinstance) is not isinstance
		or namespace.get("all", all) is not all
		or digest != _CHECK
		or mapping.items is not records._snapshot_items_view
		or mapping.get is not records._get
		or mapping.__contains__ is not records._contains
		or records._originals.get("get") is not dict.get
		or records._originals.get("items") is not dict.items
		or records._originals.get("__contains__") is not dict.__contains__
	):
		return original
	return needs_restore


def needs_restore(npc):
	"""Сохраняет порядок чтения полей без генераторов для каждой версии анкеты."""
	if not isinstance(npc, dict) and not isinstance(npc, Mapping):
		return False
	appearance = npc.get("appearance")
	if not isinstance(appearance, dict) and not isinstance(appearance, Mapping):
		return True
	if npc.get("i") or "strands_the_front" not in appearance or "preferences" not in appearance:
		return True
	if npc.get("gender_npc") == _FEMALE:
		return (
			"form_of_waist" not in appearance
			or "form_of_hand" not in appearance
			or "legs_hips" not in appearance
		)
	return "type_body_in_male" not in appearance


def string_keys(value):
	"""Проверяет физические ключи словаря без вызова переопределённого итератора."""
	return all(type(key) is str for key in dict.__iter__(value))


def previous(owner, fields, check, pages, mapping, keys=string_keys):
	"""Подставляет историческую внешность только во временную анкету."""
	if type(owner) is mapping:
		# У чтения страницы есть побочный эффект в LRU. Для неизвестных
		# ключей сохраняем также вызовы __hash__ при копировании словаря.
		if (
			check is needs_restore
			and pages._page(owner) is None
			and keys(owner)
		):
			return {
				"i": dict.get(owner, "i"),
				"gender_npc": dict.get(owner, "gender_npc"),
				"appearance": fields,
			}
		result = dict(pages.snapshot_items(owner))
	else:
		result = dict(owner)
	result["appearance"] = fields
	return result
