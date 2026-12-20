"""Сначала решения, затем пары, перераспределение мест и публикация."""

from .primary import apply
from .outings import agree
from .capacity import redistribute
from ..bridge.writes import writer


def _ordered(batch, roster, now):

	s = batch.store
	runtime = s.academy_distribution_runtime
	mapping = getattr(s, "dict", dict)
	school = tuple(s.event_of_location_for_school())
	contexts = [
		{
			"locked": lock,
			"school_locations": school,
			"hour": now % 1440 // 60,
			"day": batch.day % 7 + 1,
			"rain": s.is_rain,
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
	changed |= yield from agree(
		s, runtime, batch, rerouted, touched, decisions, mapping, contexts, now
	)
	changed |= yield from redistribute(
		s, runtime, batch, touched, decisions, mapping, contexts, school, now, registered
	)
	if changed:
		runtime.publish_locations(s.location_dict, touched.items())
		s.npc_in_location = s.give_all_npc_in_loc(runtime.actors())
	yield from s.academy_time_runtime.iter_call(
		runtime.finish, runtime.finish_steps, now, list(touched.items()), decisions
	)
	return changed
