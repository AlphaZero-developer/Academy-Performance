"""Соглашения пар применяются строго в порядке игры."""

from ..bridge.layout import Row
from .commit import _commit


def agree(store, runtime, batch, rerouted, touched, decisions, mapping, contexts, now):
	changed = False
	if len(rerouted) > 1:
		agreements = store.rnpc_coordinate_couple_outings(runtime.actors(), rerouted)
		for first, second, destination in agreements:
			for actor, partner in ((first, second), (second, first)):
				npc = runtime._actors[actor]
				touched[actor] = npc
				state = dict(npc["_routine_state"])
				until = min(decisions[first]["until"], decisions[second]["until"], now + 120)
				state["outing"] = {"location": destination, "partner": partner, "until": until}
				result = mapping(
					dict(
						decisions[actor], location=destination, until=until, reason="agreed_outing"
					)
				)
				context = contexts[batch.rows[id(npc)][Row.LOCKED]]
				npc["_routine_state"] = _commit(
					batch, npc, state, now, context, mapping(result), mapping
				)
				decisions[actor] = result
				changed = True
				yield None

	return changed
