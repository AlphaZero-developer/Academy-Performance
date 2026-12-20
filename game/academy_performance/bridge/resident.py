"""Проверка и упаковка готового расписания."""

from .layout import _HOME, _CAMPUS, _LOCKS
from .records import _reader


def prepared(self, buf, actor, npc, opened, protected, partner):
	read = _reader(npc)
	if type(read) is not type({}.get) or read.__name__ != "get" or not isinstance(npc, dict):
		return
	old = read("_routine_state")
	if type(old) is not dict or not old or old.get("version") != 1:
		return
	p = old.get("profile")
	if (
		type(p) is not dict
		or not p
		or p.get("actor") != actor
		or p.get("version") != 1
		or p.get("leisure_version") != 2
		or p.get("home_location") != _HOME
		or p.get("meal_location") not in (_HOME, "cafe")
		or type(p["preferred_places"]) is not tuple
		or "nudist_beach" in p["preferred_places"]
		or type(p["place_weights"]) is not dict
		or type(old["sleep_log"]) is not list
		or not 120 <= p["sleep_duration"] <= 720
		or not 180 <= p["sleep_need"] <= 720
		or not 0 <= p["sleep_start"] < 1440
		or type(old["updated_at"]) is not int
		or old["updated_at"] > self.now
	):
		return
	ident = read("id_npc")
	if type(ident) is not int or actor != "npc" + str(ident) or ident <= 0:
		return
	value = read("school_class_npc", read("class_npc", 1))
	room = self.rooms.get(value) if type(value) in (str, int) else None
	if room is None:
		room = self.store.rnpc_classroom(npc)
	teacher = bool(read("is_this_teacher"))
	work = p.get("work")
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
	resp = 100 - self.ar._clamp(read("school_absenteeism", 50), fallback=50)
	locked = actor in protected or any(map(read, _LOCKS))
	i = len(self.rows)
	k = 80 * i
	buf[k] = ident
	buf[k + 2] = 0
	buf[k + 7] = locked
	buf[k + 11] = self.precise and old["updated_at"] >= self.since
	buf[k + 15] = resp
	buf[k + 29] = bool(
		read("permanently_in_home") and old.get("legacy_home_until", self.now + 1) > self.now
	)
	buf[k + 31] = actor == partner and read("gender_npc") == 2
	buf[k + 32] = club in opened
	buf[k + 33] = (
		self.store.rnpc_nudist_allowed(npc)
		if type(read("bravery")) not in (int, float) or read("bravery") > 70
		else False
	)
	buf[k + 36] = mask
	buf[k + 79] = 1
	self.rows[id(npc)] = [i * 44, p, resp, club, campus, 0, old, locked]
	return old, p, npc
