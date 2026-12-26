"""Повторная сверка живых позиций после прерываний."""

import functools

from ..scratch import _local


def build(runtime):
	sync_locations = runtime._sync_locations

	@functools.wraps(sync_locations)
	def sync(processed):
		if not getattr(_local, "active", None):
			return sync_locations(processed)

		locations, positions = runtime._locations, runtime._actor_locations
		actors, changed = runtime._actors, runtime._changed_locations
		for actor, npc in processed:
			if actor not in actors:
				continue
			place = runtime.movement_location(npc.get("location_npc"))
			old = positions.get(actor)
			members = locations.get(place)
			if old == place and members is not None and actor in members and actor in positions:
				continue
			if old != place:
				changed.update((old, place))
				previous = locations.get(old)
				if previous is not None:
					previous.discard(actor)
					if not previous:
						locations.pop(old, None)
			if members is None:
				members = locations[place] = set()
			members.add(actor)
			positions[actor] = place

	return sync
