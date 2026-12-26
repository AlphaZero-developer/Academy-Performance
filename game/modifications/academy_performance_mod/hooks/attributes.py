"""Зависимости характеристик героя для рюкзака, карты и портрета."""

import functools
from collections.abc import Mapping
from types import CodeType

_FUNCTIONS = ("stats_mc", "main_character_base_stats", "effects_of_mc", "limit_of_attributes")
_STATS = ("authority", "forces", "agility", "lucky", "stamina", "science", "cunning", "erudition")
_VALUES = tuple(prefix + field + "_gg" for field in _STATS for prefix in ("stats_", "dop_stats_"))
_COLLECTIONS = ("buff_for_cinema_attribute", "tattos_and_piercing", "scars_list")
_SCALARS = (str, int, float, bool, type(None))


@functools.lru_cache(maxsize=8)
def _dependencies(names):
	# Кэш содержит только имена. Функции, записи и значения из store в нём не остаются.
	keys = {key for group in names for key in group if not key.endswith("_info")}
	return tuple(sorted(keys.difference(_VALUES, _COLLECTIONS, ("features",))))


def build(lists):
	"""Возвращает совместимый ключ. Нестандартные функции обрабатывает исходный код."""
	original = lists.mc_stats_key
	fingerprint = getattr(lists, "_state_fingerprint", None) or lists.academy_ui_cache.frozen

	@functools.wraps(original)
	def stats_key(store):
		namespace = vars(store)
		functions = []
		names = []
		for name in _FUNCTIONS:
			function = namespace.get(name)
			code = getattr(function, "__code__", None)
			if code is not None and type(code) is not CodeType:
				return original(store)
			functions.append((name, id(function), id(code)))
			if code is not None:
				names.append(code.co_names)

		inputs = {}
		for key in _dependencies(tuple(names)):
			value = namespace.get(key)
			if isinstance(value, _SCALARS):
				inputs[key] = value
		for key in _VALUES:
			inputs[key] = namespace.get(key)
		for key in _COLLECTIONS:
			inputs[key] = fingerprint(namespace.get(key))

		hero = namespace.get("mc_appearance")
		appearance = hero.get("appearance", {}) if isinstance(hero, Mapping) else {}
		inputs["features"] = fingerprint(appearance.get("features_of_appearance_npc", {}))
		return tuple(functions), tuple(sorted(inputs.items()))

	return stats_key
