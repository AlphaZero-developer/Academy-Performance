"""Проверка одноразового снимка, общей нумерации объектов и отмены."""

import pickle
from types import SimpleNamespace

from prepared import Prefix


def fixture():
	shared = ("ключ", 123)
	other = ("строка", "изменение")
	nested = []
	state = [shared] * 12000 + [("history", nested), other]
	nested.append(state)
	entry = SimpleNamespace(purged=True, objects=[(nested, state)])
	log = SimpleNamespace(log=[entry], current=None)
	return ({"x": shared}, log), state


def main():
	obj, state = fixture()
	prefix = Prefix()
	steps = list(prefix.prepare(obj[1]))
	assert len(steps) == 2
	output, _ = prefix.measure(obj)
	root, log = pickle.loads(output)
	nested, restored = log.log[0].objects[0]
	assert nested[0] is restored and restored[-2][1] is nested
	assert root["x"] is restored[0] is restored[11999]
	assert restored[-1] == state[-1]
	assert prefix.measure(obj) is None

	for action in ("replace", "remove", "cancel", "reload"):
		obj, state = fixture()
		prefix = Prefix()
		task = prefix.prepare(obj[1])
		next(task)
		if action == "cancel":
			task.close()
			try:
				next(prefix.prepare(obj[1]))
			except RuntimeError:
				pass
			else:
				raise AssertionError("Повторная подготовка после отмены")
		else:
			list(task)
		if action == "replace":
			state[0] = tuple(list(state[0]))
		elif action == "remove":
			obj[1].log.clear()
		elif action == "reload":
			obj, _ = fixture()
		assert prefix.measure(obj) is None
	print("PASS memo, cycles, aliases, replacement, cancellation, reload")


if __name__ == "__main__":
	main()
