from pathlib import Path
import sys
import pickle
from types import SimpleNamespace
from mixed import Prefix
from merge import Merge


class LateChange:
	"""Моделирует редуктор, изменивший список во время dump."""

	def __init__(self, state):
		self.state = state

	def __reduce__(self):
		self.state.append(("late", 1))
		return (int, (1,))


def sample():
	state = []
	link = {}
	pair = ("leaf", 1)
	state.extend([("a", link), pair, ("b", state), ("c", link), pair] * 2000)
	link["ref"] = state
	entry = SimpleNamespace(purged=True, objects=[(link, state), (link, state)])
	log = SimpleNamespace(log=[entry], current=None)
	return ({"p": pair, "state": state}, log)


def check(worker):
	obj = sample()
	prefix = Prefix(worker)
	list(prefix.prepare(obj[1]))
	obj[0]["state"][0][1]["current"] = 42
	data, _ = prefix.measure(obj)
	root, log = pickle.loads(data)
	state = root["state"]
	assert state is log.log[0].objects[0][1] is log.log[0].objects[1][1]
	assert state[0][1] is state[3][1] is log.log[0].objects[0][0]
	assert state[2][1] is state and state[0][1]["ref"] is state
	assert state[1] is state[4] is root["p"] and state[-1] is state[1]
	assert state[0][1]["current"] == 42
	assert prefix.measure(obj) is None

	for action in ("replace", "remove", "cancel", "reload", "append"):
		obj = sample()
		prefix = Prefix(worker)
		steps = prefix.prepare(obj[1])
		next(steps)
		if action == "cancel":
			steps.close()
		else:
			list(steps)
		state = obj[0]["state"]
		if action == "replace":
			state[0] = tuple(list(state[0]))
		elif action == "remove":
			obj[1].log.clear()
		elif action == "reload":
			obj = sample()
		elif action == "append":
			state.append(("new", True))
		assert prefix.measure(obj) is None
	obj = sample()
	prefix = Prefix(worker)
	list(prefix.prepare(obj[1]))
	obj[0]["change"] = LateChange(obj[0]["state"])
	assert prefix.measure(obj) is None

	flat = [("value", 100), ("value", -10), ("name", "тест")]
	entry = SimpleNamespace(purged=True, objects=[(None, flat)])
	log = SimpleNamespace(log=[entry], current=None)
	prefix = Prefix(worker)
	list(prefix.prepare(log))
	stream, _ = prefix.measure((flat, log))
	restored, history = pickle.loads(stream)
	assert restored == flat and restored is history.log[0].objects[0][1]
	return data


if __name__ == "__main__":
	expected = check(None)
	if len(sys.argv) > 1:
		assert check(Merge(Path(sys.argv[1]).resolve())) == expected
		print("PASS native merge")
	print("PASS mixed aliases, cycles, mutation, cancellation, reload")
