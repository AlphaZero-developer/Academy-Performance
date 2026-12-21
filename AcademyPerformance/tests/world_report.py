"""Сверка JSONL из двух запусков School.exe. Время в мс, память в МиБ."""

import json
import sys
from pathlib import Path
from statistics import median


def rows(path):
	data = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()]
	assert data[-1]["event"] == "complete", path
	assert sum(row["event"] == "begin" for row in data) == 1, path
	return data


def states(data):
	return [
		(item["records"], item["sha"], item["rng"]) for item in data if item["event"] == "digest"
	]


def verify(stock, mod):
	for data, enabled in ((stock, False), (mod, True)):
		assert next(item["active"] for item in data if item["event"] == "begin") is enabled
		assert sum(row["event"] == "load" for row in data) == 3
		assert sum(row["event"] == "auto" for row in data) == 1
		assert all(row["size"] > 0 for row in data if row["event"] == "bytes")
		assert len(states(data)) == 8
		assert len(set(states(data)[1:])) == 1, "state changed after save or load"
		for row in data:
			if row["event"] == "rollback":
				assert row["restored"] and row["replay"], row
	assert states(stock) == states(mod), "different records or RNG"
	assert next(row["count"] for row in mod if row["event"] == "templates") > 0
	hooks = next(item for item in mod if item["event"] == "hooks")
	for key in ("rollback", "graph", "progress"):
		assert hooks[key].startswith("ap_npc."), hooks


def verify_removed(path, *sources):
	"""Сравнивает записи из нового процесса без мода в порядке загрузки слотов."""
	loaded = rows(path)
	assert not next(row["active"] for row in loaded if row["event"] == "begin")
	hooks = next(row for row in loaded if row["event"] == "hooks")
	assert hooks["rollback"] == "renpy.rollback"
	assert hooks["graph"] == "academy_npc_persistence"
	expected = []
	for source in sources:
		data = rows(source)
		assert next(row["active"] for row in data if row["event"] == "begin")
		expected.append(states(data)[-1][:2])
	assert expected and [state[:2] for state in states(loaded)] == expected
	print("PASS", len(expected), "slots without mod")


def summary(data, aggregate=median):
	values = []
	for event in ("generate", "schedule", "save", "auto", "load"):
		stages = [row for row in data if row["event"] == event]
		for key in ("seconds", "cpu"):
			values.append(round(1000 * aggregate(row[key] for row in stages)))
	values.append(round(max(row["peak"] for row in data if "peak" in row)))
	values.append(median(row["size"] for row in data if row["event"] == "bytes"))
	return values


def compare(*paths):
	if not paths or len(paths) % 2:
		raise ValueError("expected pairs of stock and mod logs")
	stock, mod = [], []
	reference = None
	for first, second in zip(paths[::2], paths[1::2]):
		before, after = rows(first), rows(second)
		verify(before, after)
		if reference is None:
			reference = states(before)
		assert states(before) == reference, "different initial world"
		stock.extend(before)
		mod.extend(after)
	print(
		"records metric generation CPU schedule CPU save CPU auto CPU load CPU peak_MiB median_bytes"
	)
	for label, aggregate in (("median", median), ("P95", percentile)):
		pairs = zip(summary(stock, aggregate), summary(mod, aggregate))
		print(reference[0][0], label, *[f"{a}/{b}" for a, b in pairs])


def percentile(values):
	"""Ближайший ранг без интерполяции между прогонами."""
	from math import ceil

	ordered = sorted(values)
	return ordered[ceil(len(ordered) * 0.95) - 1]


if __name__ == "__main__":
	if sys.argv[1:2] == ["--removed"]:
		verify_removed(*sys.argv[2:])
	else:
		compare(*sys.argv[1:])
