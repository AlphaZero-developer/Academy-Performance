"""Одно перемещение и занятие до первой точки прерывания."""

from .commit import _commit
from ..bridge.writes import release_idle
from ..bridge.records import _reader


def apply(batch, actor, npc, now, contexts, mapping, school, decisions, rerouted, registered):
	s = batch.store
	fast = registered(npc)
	put = dict.__setitem__ if fast else type(npc).__setitem__
	read = dict.get.__get__(npc) if fast else _reader(npc)
	previous = read("_routine_state")
	row = batch.rows[id(npc)]
	context = contexts[row[7]]
	applied = previous.get("applied") or {}
	state = previous
	if (
		applied.get("kind") in ("lesson", "school_break", "meal")
		and batch.ar._num(applied.get("until")) > now
	):
		context["observed_until"] = now
		state = previous.copy()
		state["attendance"] = batch.advance(npc, previous, now, context)["attendance"]
	row[5] = 1
	result = batch.decision(npc, state, now, context)
	if result["kind"] in ("meal", "free") and (
		state.get("capacity_until", now) > now or state.get("outing")
	):
		context["rain"] = s.is_rain
		result = s._rnpc_routine_plan(actor, npc, state, now, context, result)
	decisions[actor] = result
	changed = _move(s, actor, npc, now, context, school, applied, result, rerouted, read, put, fast)
	state = _commit(batch, npc, state, now, context, mapping(result), mapping, read=read)
	if previous != state:
		put(npc, "_routine_state", state)
	put(npc, "_routine_fatigue", state.get("fatigue", 0))
	return changed


def _move(s, actor, npc, now, context, school, applied, result, rerouted, read, put, fast):
	release_pair = s._rnpc_routine_release_pair
	in_progress = s.rnpc_activity_bout_in_progress
	restrict = s.rnpc_restricted_destination
	changed = False
	old_position = read("location_npc")
	if result["kind"] != "locked":
		can_finish_bout = (
			result["kind"] == "free" or result["kind"] == "school_break" and old_position in school
		)
		preserve_bout = can_finish_bout and in_progress(actor, npc)
		destination = old_position if preserve_bout else result["location"]

		interval_skip = (
			result["kind"] == "free"
			and getattr(s.persistent, "interval_calculations", 0) == 1
			and int(actor[3:]) % 2 != context["hour"] % 2
		)
		if (
			result["kind"] == "free"
			and interval_skip
			and s.rnpc_activity_location_available(npc, old_position)
		):
			destination = old_position
		if isinstance(destination, str) and destination:
			if destination == "nudist_beach":
				destination = restrict(npc, destination)
			if destination != old_position:
				release_idle(actor, npc, release_pair, fast)
				put(npc, "location_npc", destination)
				put(npc, "activity", 0)
				changed = True
		activity = result.get("activity")
		if activity is None and (
			read("activity") == 126
			or applied.get("kind") not in (None, "free", "school_break")
			and read("activity") == applied.get("activity")
		):
			put(npc, "activity", 123 if read("location_npc") in ("apartament", "home") else 0)
			changed = True
		if activity is not None and isinstance(activity, int) and not isinstance(activity, bool):
			if read("activity") != activity:
				release_idle(actor, npc, release_pair, fast)
				put(npc, "activity", activity)
				changed = True
			put(npc, "dominator_activity", True)
		asleep = result["kind"] == "sleep" and read("activity") == 126
		if read("activity") == 121 and result["kind"] == "home":
			put(npc, "is_take_a_shower", True)
		if bool(read("is_sleeping")) != asleep:
			put(npc, "is_sleeping", asleep)
			changed = True
		if (
			result["kind"] == "free"
			and not preserve_bout
			and not interval_skip
			and (
				applied.get("until", 0) <= now
				or applied.get("kind") != "free"
				or old_position != read("location_npc")
			)
		):
			rerouted.add(actor)

	return changed
