"""Парные занятия и совместные выходы сохраняют порядок обращений к RNG."""

import functools

from ..scratch import _local


def install(store, runtime, hooks):
	outings = hooks.rnpc_coordinate_couple_outings
	bout = hooks.rnpc_activity_bout_in_progress
	release = hooks._rnpc_routine_release_pair

	@functools.wraps(outings)
	def coordinate(roster, rerouted):
		if (
			getattr(_local, "active", None)
			and roster is runtime._items
			and not store.persistent.no_activity
			and not getattr(store, "academy_group_activity_disabled", False)
			and all(
				runtime._actors[actor].get("romantic_partner") in (False, None, 0, "")
				for actor in rerouted
				if actor in runtime._actors
			)
		):
			return ()
		return outings(roster, rerouted)

	@functools.wraps(bout)
	def in_progress(actor, npc):
		if (
			getattr(_local, "active", None)
			and not npc.get("_group_activity_owned")
			and not getattr(store, "academy_group_activity_state", {}).get(npc.get("location_npc"))
		):
			return False
		return bout(actor, npc)

	@functools.wraps(release)
	def release_pair(actor, npc):
		if not getattr(_local, "active", None):
			return release(actor, npc)
		current = npc.get("npc_activity")
		if (type(current) is int and current == 0) or not store.academy_activity_id(current):
			npc["npc_activity"] = 0
			npc.pop("_group_activity_owned", None)
			return
		return release(actor, npc)

	hooks.rnpc_coordinate_couple_outings = coordinate
	hooks.rnpc_activity_bout_in_progress = in_progress
	hooks._rnpc_routine_release_pair = release_pair
