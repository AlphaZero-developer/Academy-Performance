"""Проверка и упаковка готового расписания."""

from ..rules import (
	DAY,
	MAX_SLEEP,
	MIN_SLEEP_DURATION,
	MIN_SLEEP_NEED,
	POLICY_VERSION,
	PROFILE_VERSION,
)
from .layout import _CAMPUS, _HOME, _LOCKS, Request, Response
from .records import _reader


def prepared(self, buffer, actor, npc, opened, protected, partner):
	read = _reader(npc)
	if type(read) is not type({}.get) or read.__name__ != "get" or not isinstance(npc, dict):
		return
	previous = read("_routine_state")
	if type(previous) is not dict or not previous or previous.get("version") != PROFILE_VERSION:
		return
	profile = previous.get("profile")
	if (
		type(profile) is not dict
		or not profile
		or profile.get("actor") != actor
		or profile.get("version") != PROFILE_VERSION
		or profile.get("leisure_version") != POLICY_VERSION
		or profile.get("home_location") != _HOME
		or profile.get("meal_location") not in (_HOME, "cafe")
		or type(profile["preferred_places"]) is not tuple
		or "nudist_beach" in profile["preferred_places"]
		or type(profile["place_weights"]) is not dict
		or type(previous["sleep_log"]) is not list
		or not MIN_SLEEP_DURATION <= profile["sleep_duration"] <= MAX_SLEEP
		or not MIN_SLEEP_NEED <= profile["sleep_need"] <= MAX_SLEEP
		or not 0 <= profile["sleep_start"] < DAY
		or type(previous["updated_at"]) is not int
		or previous["updated_at"] > self.now
	):
		return
	actor_id = read("id_npc")
	if type(actor_id) is not int or actor != "npc" + str(actor_id) or actor_id <= 0:
		return
	value = read("school_class_npc", read("class_npc", 1))
	room = self.rooms.get(value) if type(value) in (str, int) else None
	if room is None:
		room = self.store.rnpc_classroom(npc)
	teacher = bool(read("is_this_teacher"))
	work = profile.get("work")
	if teacher or read("work_of_RNPCs") or work:
		# При смене графика штатный _profile также сдвигает окно сна.
		if work != self.ar._work_spec(npc, {"school_location": room}):
			return
	if work and type(work) is not dict:
		return
	if room not in self.campuses:
		campus = (room,) + _CAMPUS
		self.campuses[room] = (
			campus,
			sum(1 << j for j, place in enumerate(campus) if place in opened),
		)
	campus, mask = self.campuses[room]
	club = self.ar._CLUBS.get(read("club_npc_name"))
	responsibility = 100 - self.ar._clamp(read("school_absenteeism", 50), fallback=50)
	locked = actor in protected or any(map(read, _LOCKS))
	row_number = len(self.rows)
	offset = Request.WIDTH * row_number
	buffer[offset + Request.ACTOR_ID] = actor_id
	buffer[offset + Request.INITIAL] = 0
	buffer[offset + Request.LOCKED] = locked
	buffer[offset + Request.PRECISE] = self.precise and previous["updated_at"] >= self.since
	buffer[offset + Request.RESPONSIBILITY] = responsibility
	buffer[offset + Request.STAY_HOME] = bool(
		read("permanently_in_home") and previous.get("legacy_home_until", self.now + 1) > self.now
	)
	buffer[offset + Request.HYGIENE] = actor == partner and read("gender_npc") == 2
	buffer[offset + Request.CLUB_OPEN] = club in opened
	buffer[offset + Request.BEACH_ALLOWED] = (
		self.store.rnpc_nudist_allowed(npc)
		if type(read("bravery")) not in (int, float) or read("bravery") > 70
		else False
	)
	buffer[offset + Request.CAMPUS_MASK] = mask
	buffer[offset + Request.NATIVE_PACK] = 1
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
	return previous, profile, npc
