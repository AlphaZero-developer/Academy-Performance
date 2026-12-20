"""Сначала решения, затем пары, перераспределение мест и публикация."""

from ..bridge.writes import writer
from ..rules import DAY
from .capacity import redistribute
from .outings import agree
from .primary import apply


def _ordered(batch, roster, now):
	store = batch.store
	runtime = store.academy_distribution_runtime
	mapping = getattr(store, "dict", dict)
	school = tuple(store.event_of_location_for_school())
	contexts = [
		{
			"locked": lock,
			"school_locations": school,
			"hour": now % DAY // 60,
			"day": batch.day % 7 + 1,
			"rain": store.is_rain,
			"init_history": False,
		}
		for lock in (False, True)
	]
	registered = writer(runtime)
	changed, rerouted = False, set()
	touched = dict(roster)
	decisions = runtime.decisions()
	for actor, npc in roster:
		changed |= apply(
			batch, actor, npc, now, contexts, mapping, school, decisions, rerouted, registered
		)
		yield None

	# Даже если кто-то уже переехал, обе стадии должны завершиться полностью.
	changed |= yield from agree(
		store, runtime, batch, rerouted, touched, decisions, mapping, contexts, now
	)
	changed |= yield from redistribute(
		store, runtime, batch, touched, decisions, mapping, contexts, school, now, registered
	)
	if changed:
		runtime.publish_locations(store.location_dict, touched.items())
		store.npc_in_location = store.give_all_npc_in_loc(runtime.actors())
	yield from store.academy_time_runtime.iter_call(
		runtime.finish, runtime.finish_steps, now, list(touched.items()), decisions
	)
	return changed
