"""Сверка проверки анкет с загруженным скриптом 0.983 в изолированном School.exe."""

from itertools import product
from types import MappingProxyType

_FIELDS = (
	"strands_the_front",
	"preferences",
	"form_of_waist",
	"form_of_hand",
	"legs_hips",
	"type_body_in_male",
)


def _records():
	for value in (None, {}, {"appearance": None}, {"appearance": []}):
		yield value
	for flags in product((False, True), repeat=len(_FIELDS)):
		fields = {name: None for name, present in zip(_FIELDS, flags) if present}
		for gender, legacy in product((None, 0, 1, 2, 3), (None, False, 0, 1, "")):
			row = {"gender_npc": gender, "appearance": fields, "i": legacy}
			yield row
			yield MappingProxyType(dict(row, appearance=MappingProxyType(fields)))


def compare(api):
	"""Возвращает число сверенных состояний, прерывает тест при первом расхождении."""
	import academy_npc_records as records
	from ap_npc.hooks import history_check

	original = api.store._npc_needs_restore
	mapping = api.revertable.RevertableDict
	check = history_check.select(original, mapping, records)
	assert check is history_check.needs_restore

	def other(row):
		return "extra" in row

	assert history_check.select(other, mapping, records) is other
	for count, row in enumerate(_records(), 1):
		assert check(row) is original(row), count
	return count
