"""Статистика завершённых проходов ui_latency. Время в миллисекундах, без прогрева."""

import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path


def distribution(values):
	"""Возвращает медиану, P95 и P99 по ближайшему рангу. Пустая серия недопустима."""
	data = sorted(values)
	n = len(data)
	return statistics.median(data), data[math.ceil(.95 * n) - 1], data[math.ceil(.99 * n) - 1]


def show(values):
	"""Форматирует три значения распределения в миллисекундах."""
	return " / ".join(f"{value:.2f}" for value in distribution(values))


def load(path):
	"""Проверяет число NPC, порядок экранов, завершение и наличие кадров."""
	rows = [json.loads(line) for line in Path(path).read_text(encoding="utf8").splitlines()]
	header = rows.pop(0)
	assert header["actors"] == 400
	groups = defaultdict(list)
	passes = defaultdict(list)
	expected = header.get("screens")
	trial = 0
	current = []
	for row in rows:
		if "name" in row:
			assert 0 <= row["queue"] <= row["first"] <= row["done"]
			assert row["frames"] and min(dt for dt, draw in row["frames"]) > 0
			current.append(row)
			continue
		assert row["trial"] == trial and current
		assert all(r["trial"] == trial for r in current)
		trial += 1
		actual = [r["name"] for r in current]
		if expected is None:
			expected = actual
		assert expected == actual
		if row["trial"] and not row.get("profile"):
			active = current[0]["active"]
			assert all(r["active"] == active for r in current)
			groups[active].extend(current)
			passes[active].append(row)
		current = []
	assert not current and groups
	if "trials" in header:
		assert trial == header["trials"] + 1
	return header["cores"], groups, passes


def compare(groups, field):
	"""Сравнивает все повторы каждого экрана, включая различия внутри одного режима."""
	digests = defaultdict(set)
	for rows in groups.values():
		for row in rows:
			if field in row:
				digests[row["name"]].add(row[field])
	if digests:
		changed = [name for name, hashes in digests.items() if len(hashes) != 1]
		print(field, "stable", len(digests) - len(changed), "/", len(digests), *changed)


def compare_tiles(groups):
	"""Отличает стабильное расхождение режимов от изменения внутри серии."""
	if not groups.get(False) or not groups.get(True):
		return
	names = dict.fromkeys(r["name"] for r in groups[True] if "tiles" in r)
	for name in names:
		samples = []
		for mode in (False, True):
			frames = [r["tiles"] for r in groups[mode] if r["name"] == name]
			assert len(frames) >= 2
			samples.append(list(zip(*frames, strict=True)))
		dynamic = different = 0
		for before, after in zip(*samples, strict=True):
			if len(set(before)) > 1 or len(set(after)) > 1:
				dynamic += 1
			elif before[0] != after[0]:
				different += 1
		print(name, "tiles", len(samples[0]), "dynamic", dynamic, "different", different)


def report(rows, passes, cores):
	"""Печатает сводку без пользовательских данных."""
	wall = sum(row["seconds"] for row in passes)
	cpu = sum(row["cpu"] for row in passes) / wall / cores
	ram = statistics.median(row["ram"] for row in passes) / 2**20
	print(f"n={len(rows)}, CPU={cpu:.2%}, RAM={ram:.0f} MiB")
	for key in ("queue", "sl", "predict", "first", "done"):
		print(key, show(row[key] for row in rows))
	frames = [pair for row in rows for pair in row["frames"]]
	print("frames", len(frames), show(dt for dt, draw in frames))
	print("draw", show(draw for dt, draw in frames))
	for name in dict.fromkeys(row["name"] for row in rows):
		sample = [row for row in rows if row["name"] == name]
		print(name, *(show(row[k] for row in sample) for k in ("first", "done")))


if __name__ == "__main__":
	for path in sys.argv[1:]:
		cores, groups, passes = load(path)
		for field in ("geometry", "pixels"):
			compare(groups, field)
		compare_tiles(groups)
		for active, rows in groups.items():
			print(Path(path).name, "active", active)
			report(rows, passes[active], cores)
