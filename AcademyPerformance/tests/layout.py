"""Проверка соответствия объявлений ABI без запуска игры или загрузки DLL."""

import re
import runpy
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
BRIDGE = PROJECT.parent / "game" / "modifications" / "academy_performance_mod" / "bridge"
PYTHON = runpy.run_path(str(BRIDGE / "layout.py"))
RUST = (PROJECT / "src/ffi/layout.rs").read_text(encoding="utf-8")


def columns(table):
	"""Читаем только константы одного модуля, так как имена полей повторяются."""
	body = RUST.split(f"mod {table} {{", 1)[1].split("}", 1)[0]
	fields = re.findall(r"pub const (\w+): [iu]size = (\d+);", body)
	return {name: int(index) for name, index in fields}


def constants(cls):
	return {name: value for name, value in vars(cls).items() if name.isupper()}


def test_row_offsets():
	for name in ("Request", "Response"):
		assert constants(PYTHON[name]) == columns(name.lower())


def test_fixed_size_arrays():
	request, response = PYTHON["Request"], PYTHON["Response"]
	assert PYTHON["_ROW"].size == 8 * request.WIDTH
	assert request.SLEEP_LOG - request.WEIGHTS == PYTHON["MAX_PLACES"]
	history_width = 2 * PYTHON["MAX_SLEEP_INTERVALS"]
	assert request.NATIVE_PACK - request.SLEEP_LOG == history_width
	assert response.INTEGER_MASK - response.SLEEP_LOG == history_width
	for name in ("ABI_VERSION", "MAX_PLACES", "MAX_SLEEP_INTERVALS"):
		assert re.search(rf"const {name}: \w+ = {PYTHON[name]};", RUST), name


def test_python_key_order():
	keys = PYTHON["_KEYS"]
	expected = {"COUNT": len(keys)}
	for index, key in enumerate(keys):
		name = "AGGRESSIVE" if key == "Агрессивный" else key.upper()
		expected[name] = index
	assert expected == columns("key")


def test_decision_codes():
	source = (PROJECT / "src/schedule/outcome.rs").read_text(encoding="utf-8")
	body = source.split("enum Kind {", 1)[1].split("}", 1)[0]
	codes = {}
	for name, value in re.findall(r"(\w+) = (\d+),", body):
		key = re.sub(r"(?<!^)([A-Z])", r"_\1", name).upper()
		codes[key] = int(value)
	assert constants(PYTHON["Kind"]) == codes


if __name__ == "__main__":
	test_row_offsets()
	test_fixed_size_arrays()
	test_python_key_order()
	test_decision_codes()
	print("PASS ABI offsets, array sizes, Python keys and decision codes")
