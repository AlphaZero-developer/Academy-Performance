"""Упаковка новой или изменившейся анкеты через функции игры."""

import math

from ..rules import (
	DAY,
	DEFAULT_BREAK,
	MAX_SLEEP,
	MIN_PLACE_WEIGHT,
	MIN_SHIFT_FOR_BREAK,
	MIN_SLEEP_DURATION,
	MIN_SLEEP_NEED,
	PREFERRED_BEACH_WEIGHT,
	PROFILE_VERSION,
)
from .layout import (
	_CAMPUS,
	_HOME,
	_ROW,
	MAX_PLACES,
	MAX_SLEEP_INTERVALS,
	UNKNOWN_DAY,
	Response,
)


def pack(self, data, actor, npc, opened, protected, partner):
	ar, store, now = self.ar, self.store, self.now
	actor_id = int(actor[3:])
	if (
		not 0 < actor_id <= 2**31 - 1
		or (npc.get("id_npc") != actor_id and ar._identity(npc) != actor)
		or id(npc) in self.rows
	):
		return
	previous = npc.get("_routine_state") or {}
	if previous and (
		previous.get("version") != ar.VERSION
		or previous.get("profile", {}).get("actor") != actor
		or previous.get("profile", {}).get("leisure_version") != ar.POLICY_VERSION
	):
		return
	last = previous.get("updated_at", now)
	logs = previous.get("sleep_log", ())
	if type(last) is not int or last > now or len(logs) > MAX_SLEEP_INTERVALS:
		return
	if any(type(a) is not int or type(b) is not int or b <= a for a, b in logs):
		return
	room = store.rnpc_classroom(npc)
	profile = previous.get("profile")
	if not (
		profile
		and profile.get("version") == PROFILE_VERSION
		and profile.get("work") is None
		and not npc.get("work_of_RNPCs")
		and not npc.get("is_this_teacher")
		and profile.get("home_location") == _HOME
		and type(profile.get("preferred_places")) is tuple
		and type(profile.get("place_weights")) is dict
		and 0 <= profile["sleep_start"] < DAY
		and MIN_SLEEP_DURATION <= profile["sleep_duration"] <= MAX_SLEEP
		and MIN_SLEEP_NEED <= profile["sleep_need"] <= MAX_SLEEP
	):
		profile = ar._profile(npc, previous, {"school_location": room, "sleep_location": _HOME})
	work = profile.get("work") or {}
	duration = ar._work_duration(work)
	if work and (not 0 < duration <= DAY):
		return
	places = profile["preferred_places"]
	if (
		len(places) > MAX_PLACES
		or len(set(places)) != len(places)
		or profile["meal_location"] not in (_HOME, "cafe")
		or any(
			type(profile[field]) is not int
			for field in (
				"sleep_need",
				"sleep_start",
				"sleep_duration",
				"meal_start",
				"meal_duration",
				"school_meal_start",
				"school_meal_duration",
			)
		)
	):
		return
	beach_allowed = store.rnpc_nudist_allowed(npc)
	values = profile["place_weights"]
	weights = tuple(values.get(place, 1) for place in places)
	if (
		beach_allowed
		or min(weights, default=1) < MIN_PLACE_WEIGHT
		or not math.isfinite(sum(weights))
	):
		weights = tuple(
			max(
				PREFERRED_BEACH_WEIGHT if beach_allowed and place == "beach" else MIN_PLACE_WEIGHT,
				ar._num(v, 1),
			)
			for place, v in zip(places, weights)
		)
	mask = self.masks.get((places, beach_allowed))
	if mask is None:
		mask = sum(
			1 << j
			for j, place in enumerate(places)
			if place in opened and (beach_allowed or place != "nudist_beach")
		)
		self.masks[places, beach_allowed] = mask
	if room not in self.campuses:
		campus = (room,) + _CAMPUS
		self.campuses[room] = (
			campus,
			sum(1 << j for j, place in enumerate(campus) if place in opened),
		)
	campus, school_mask = self.campuses[room]
	club = ar._CLUBS.get(npc.get("club_npc_name"))
	observed = previous.get("observed") or {}
	attendance = previous.get("attendance") or {}
	if attendance.get("policy_version") != ar.POLICY_VERSION:
		attendance = {}
	responsibility = 100 - ar._clamp(npc.get("school_absenteeism", 50), fallback=50)
	locked = store.rnpc_activity_movement_locked(actor, npc, protected)
	ill = bool(
		npc.get("common_cold")
		or npc.get("is_ill")
		or npc.get("permanently_in_home")
		and previous.get("legacy_home_until", now + 1) > now
	)
	chronotype = profile["chronotype"]
	row_number = len(self.rows)
	# Порядок задаёт Request. Последний ноль после истории сна отключает упаковку в Rust.
	_ROW.pack_into(
		data,
		row_number * _ROW.size,
		actor_id,
		last,
		not previous,
		bool(previous.get("known_history")),
		previous.get("sleep_pressure", previous.get("debt", 0)),
		previous.get("awake_since", last),
		previous.get("awake_until", 0),
		locked,
		bool(observed.get("locked")),
		bool(observed.get("asleep")),
		observed.get("until", last),
		store.academy_distribution_runtime.precision(npc, now),
		profile["sleep_need"],
		profile["sleep_start"],
		profile["sleep_duration"],
		responsibility,
		npc.get("character_trait") == "Агрессивный",
		not npc.get("is_this_milf") and not npc.get("is_this_teacher"),
		work.get("start", -1),
		duration,
		bool(work.get("school_days")),
		work.get("break_minutes", DEFAULT_BREAK) if duration >= MIN_SHIFT_FOR_BREAK else 0,
		profile["meal_start"],
		profile["meal_duration"],
		profile["school_meal_start"],
		profile["school_meal_duration"],
		attendance.get("day", UNKNOWN_DAY),
		bool(attendance.get("attend")),
		attendance.get("arrival", 0),
		ill,
		1 if chronotype in ("night_owl", "day_sleeper") else 2 if chronotype == "shift" else 0,
		actor == partner and npc.get("gender_npc") == 2,
		club in opened,
		beach_allowed,
		profile["meal_location"] == "cafe" and "cafe" in opened,
		len(work.get("locations", ())),
		school_mask,
		len(places),
		sum(weights),
		mask,
		places.index("beach") if "beach" in places else -1,
		"nudist_beach" in opened,
		len(logs),
		*weights,
		*([0] * (MAX_PLACES - len(weights))),
		*(v for pair in logs for v in pair),
		*([0] * (2 * (MAX_SLEEP_INTERVALS - len(logs)) + 1)),
	)
	self.rows[id(npc)] = [
		row_number * Response.WIDTH,
		profile,
		responsibility,
		club,
		campus,
		0,
		previous,
		locked,
	]
