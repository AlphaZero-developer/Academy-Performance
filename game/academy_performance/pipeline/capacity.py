"""Занятость обновляется сразу, свободное место может занять следующий NPC."""

from ..bridge.layout import Row
from ..bridge.writes import release_idle
from ..rules import Activity
from .commit import _commit


def redistribute(
	store, runtime, batch, touched, decisions, mapping, contexts, school, now, registered
):
	changed = False
	release_pair = store._rnpc_routine_release_pair
	in_progress = store.rnpc_activity_bout_in_progress
	capacity = max(0, int(getattr(store.persistent, "maximum_RNPCs_in_location", 20)))
	buckets, occupancy = runtime.capacity_buckets(touched.items(), capacity)
	for location, inhabitants in buckets.items():
		yield None
		overflow = len(inhabitants) - capacity
		if overflow <= 0 or location in ("apartament", "home"):
			continue
		for actor, npc in inhabitants:
			yield None
			result = decisions.get(actor)
			if result is None:
				continue
			if (
				result["kind"]
				in ("locked", "work", "work_break", "lesson", "school_break", "sleep", "manual")
				or result["kind"] != "meal"
				and in_progress(actor, npc)
			):
				continue
			destination = "apartament"
			activity, kind = (
				(Activity.HOME_MEAL, "meal")
				if result["kind"] == "meal"
				else (Activity.HOME, "home")
			)
			if (
				result["kind"] == "meal"
				and not npc.get("is_this_milf")
				and not npc.get("is_this_teacher")
				and location in school
			):
				candidates = tuple(
					dict.fromkeys(
						(store.rnpc_classroom(npc), "corridor_school", "join_school", "library")
					)
				)
				destination = next(
					(
						place
						for place in candidates
						if place != location
						and occupancy.get(place, 0) < capacity
						and store.rnpc_activity_location_available(npc, place)
					),
					None,
				)
				if destination is None:
					continue
				activity = Activity.MEAL
			fast = registered(npc)
			put = dict.__setitem__ if fast else type(npc).__setitem__
			release_idle(actor, npc, release_pair, fast)
			put(npc, "location_npc", destination)
			put(npc, "activity", activity)
			put(npc, "is_sleeping", False)
			occupancy[location] -= 1
			occupancy[destination] = occupancy.get(destination, 0) + 1

			until = min(result["until"], now + 60)
			hold = {"location": destination, "activity": activity}
			# До finish_steps решение и применённое действие доступны раздельно.
			# Две копии требуются даже при полном совпадении полей.
			data = dict(
				result,
				location=destination,
				activity=activity,
				kind=kind,
				until=until,
				reason="location_capacity",
			)
			fallback = mapping(data)
			context = contexts[batch.rows[id(npc)][Row.LOCKED]]
			put(
				npc,
				"_routine_state",
				_commit(
					batch, npc, npc["_routine_state"], now, context, mapping(data), mapping, hold
				),
			)
			decisions[actor] = fallback
			changed = True
			overflow -= 1
			if overflow <= 0:
				break
	return changed
