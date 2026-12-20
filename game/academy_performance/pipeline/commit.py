"""Публикация выбранного действия с сохранением порядка полей игры."""

from collections.abc import Mapping

from ..bridge.layout import Row
from ..diagnostics import stats
from .state import _copy_profile


def _commit(batch, npc, old, now, context, applied, mapping, hold=None, read=None):
	context["observed_until"] = applied["until"]
	if hold is not None and type(old) is dict and old.get("updated_at") == now:
		result = old.copy()
		result.pop("legacy_home_checked", None)
		result["sleep_log"] = old["sleep_log"].copy()
		result["attendance"] = old["attendance"].copy()
		result["profile"] = _copy_profile(old["profile"])
		# При переполнении NPC может только поесть или остаться дома. Сон невозможен.
		result["observed"] = dict(
			at=now,
			locked=context["locked"],
			asleep=False,
			location=hold["location"],
			activity=hold["activity"],
			until=int(applied["until"]),
		)
		if (
			applied["kind"] == "meal"
			and result["attendance"].get("attend")
			and applied["until"] > now
		):
			place = applied["location"]
			if place.startswith("school_class") or place in context["school_locations"]:
				result["attendance"].setdefault("arrived_at", now)
		batch.rows[id(npc)][Row.PHASE] += 1
		stats["repeat_reused"] += 1
	else:
		result = batch.advance(npc, old, now, context, applied, read)
	result["applied"] = applied
	for key in ("outing", "capacity_until", "capacity_hold"):
		if key in old and (hold is None or key == "outing"):
			value = old[key]
			result[key] = mapping(value) if isinstance(value, Mapping) else value
	if hold is not None:
		result["capacity_until"] = applied["until"]
		result["capacity_hold"] = mapping(hold)
	result["legacy_home_checked"] = old["legacy_home_checked"]
	return result
