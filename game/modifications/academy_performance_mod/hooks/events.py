"""Повторное использование кода условий событий при переходе между локациями."""

import ast
import functools
from types import CodeType

_TOKEN = "_ap_event_candidate_"
_SUFFIX = " and not npc_id in events_was_in_use_for_rnpcs"


def _template(compiler, condition):
	# Не подменяем текст внутри строк, атрибутов и вложенных областей видимости.
	if _TOKEN in condition:
		return None
	source = condition.replace("custom_eval(npc_id)", _TOKEN).replace("eval(npc_id)", _TOKEN)
	if source == condition:
		return None

	tree = ast.parse(source, mode="eval")
	names = sum(isinstance(node, ast.Name) and node.id == _TOKEN for node in ast.walk(tree))
	if names != source.count(_TOKEN):
		return None

	code = compiler(source, "eval", cache=False)
	if not isinstance(code, CodeType) or any(isinstance(c, CodeType) for c in code.co_consts):
		return None
	if _TOKEN not in code.co_names:
		return None
	return code, code.co_names.index(_TOKEN)


def _select(store, template, condition):
	# В оригинале eval читает имена из store. В частности, отдельный npc_id
	# в конце условия не является локальной переменной цикла.
	namespace = vars(store)
	code, slot = template
	names = list(code.co_names)
	evaluate = store.eval
	matches = store.list()
	for actor in store.all_npc_list():
		if actor not in namespace:
			continue
		if (
			type(actor) is str
			and actor.startswith("npc")
			and actor[3:].isascii()
			and actor[3:].isdigit()
		):
			names[slot] = actor
			expr = code.replace(co_names=tuple(names))
		else:
			expr = condition.replace("custom_eval(npc_id)", actor).replace(
				"eval(npc_id)", str(actor)
			)

		# Сохраняем даже повторную попытку после исключения. На первой
		# могли уже сработать random_func или другие игровые функции.
		for _ in range(2):
			try:
				if evaluate(expr):
					matches.append(actor)
				break
			except Exception:
				continue

	if not matches:
		matches.append("npc1")
	return store.renpy.random.choice(matches)


def install(store, api, hooks):
	"""Оптимизирует только поиск по строковым условиям генератора событий 0.983."""
	original = getattr(hooks, "someone_from_rnpcs", None)
	if not original or getattr(original, "_ap_events", False):
		return
	if (
		getattr(original, "__globals__", None) is not vars(store)
		or store.eval is not api.python.py_eval
	):
		return

	@functools.lru_cache(maxsize=128)
	def prepare(condition):
		try:
			return _template(api.python.py_compile, condition)
		except Exception:
			return None

	@functools.wraps(original)
	def choose(condition="True"):
		if (
			type(condition) is str
			and condition.endswith(_SUFFIX)
			and store.eval is api.python.py_eval
		):
			template = prepare(condition)
			if template is not None:
				return _select(store, template, condition)
		return original(condition)

	choose._ap_events = True
	hooks.someone_from_rnpcs = choose
