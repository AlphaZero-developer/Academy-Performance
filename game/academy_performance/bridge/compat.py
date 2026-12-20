"""Упаковка новой или изменившейся анкеты через функции игры."""

import math
from .layout import _HOME, _CAMPUS, _ROW


def pack(self, data, actor, npc, opened, protected, partner):
	ar, s, now = self.ar, self.store, self.now
	ident = int(actor[3:])
	if (
		not 0 < ident <= 2**31 - 1
		or (npc.get("id_npc") != ident and ar._identity(npc) != actor)
		or id(npc) in self.rows
	):
		return
	old = npc.get("_routine_state") or {}
	if old and (
		old.get("version") != ar.VERSION
		or old.get("profile", {}).get("actor") != actor
		or old.get("profile", {}).get("leisure_version") != ar.POLICY_VERSION
	):
		return
	last = old.get("updated_at", now)
	logs = old.get("sleep_log", ())
	if type(last) is not int or last > now or len(logs) > 12:
		return
	if any(type(a) is not int or type(b) is not int or b <= a for a, b in logs):
		return
	room = s.rnpc_classroom(npc)
	p = old.get("profile")
	if not (
		p
		and p.get("version") == 1
		and p.get("work") is None
		and not npc.get("work_of_RNPCs")
		and not npc.get("is_this_teacher")
		and p.get("home_location") == _HOME
		and type(p.get("preferred_places")) is tuple
		and type(p.get("place_weights")) is dict
		and 0 <= p["sleep_start"] < 1440
		and 120 <= p["sleep_duration"] <= 720
		and 180 <= p["sleep_need"] <= 720
	):
		p = ar._profile(npc, old, {"school_location": room, "sleep_location": _HOME})
	w = p.get("work") or {}
	duration = ar._work_duration(w)
	if w and (not 0 < duration <= 1440):
		return
	places = p["preferred_places"]
	if (
		len(places) > 12
		or len(set(places)) != len(places)
		or p["meal_location"] not in (_HOME, "cafe")
		or any(
			type(p[k]) is not int
			for k in (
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
	nude = s.rnpc_nudist_allowed(npc)
	values = p["place_weights"]
	weights = tuple(values.get(place, 1) for place in places)
	if nude or min(weights, default=1) < 0.05 or not math.isfinite(sum(weights)):
		weights = tuple(
			max(3.2 if nude and place == "beach" else 0.05, ar._num(v, 1))
			for place, v in zip(places, weights)
		)
	mask = self.masks.get((places, nude))
	if mask is None:
		mask = sum(
			1 << j
			for j, place in enumerate(places)
			if place in opened and (nude or place != "nudist_beach")
		)
		self.masks[places, nude] = mask
	if room not in self.campuses:
		campus = (room,) + _CAMPUS
		self.campuses[room] = (
			campus,
			sum(1 << j for j, place in enumerate(campus) if place in opened),
		)
	campus, school_mask = self.campuses[room]
	club = ar._CLUBS.get(npc.get("club_npc_name"))
	obs = old.get("observed") or {}
	att = old.get("attendance") or {}
	if att.get("policy_version") != ar.POLICY_VERSION:
		att = {}
	resp = 100 - ar._clamp(npc.get("school_absenteeism", 50), fallback=50)
	locked = s.rnpc_activity_movement_locked(actor, npc, protected)
	ill = bool(
		npc.get("common_cold")
		or npc.get("is_ill")
		or npc.get("permanently_in_home")
		and old.get("legacy_home_until", now + 1) > now
	)
	chrono = p["chronotype"]
	i = len(self.rows)
	# 0..11 history, 12..25 profile, 26..42 decision flags,
	# 43..54 weights, 55..78 sleep intervals, 79 native preparation flag.
	_ROW.pack_into(
		data,
		i * _ROW.size,
		ident,
		last,
		not old,
		bool(old.get("known_history")),
		old.get("sleep_pressure", old.get("debt", 0)),
		old.get("awake_since", last),
		old.get("awake_until", 0),
		locked,
		bool(obs.get("locked")),
		bool(obs.get("asleep")),
		obs.get("until", last),
		s.academy_distribution_runtime.precision(npc, now),
		p["sleep_need"],
		p["sleep_start"],
		p["sleep_duration"],
		resp,
		npc.get("character_trait") == "Агрессивный",
		not npc.get("is_this_milf") and not npc.get("is_this_teacher"),
		w.get("start", -1),
		duration,
		bool(w.get("school_days")),
		w.get("break_minutes", 30) if duration >= 360 else 0,
		p["meal_start"],
		p["meal_duration"],
		p["school_meal_start"],
		p["school_meal_duration"],
		att.get("day", -999999),
		bool(att.get("attend")),
		att.get("arrival", 0),
		ill,
		1 if chrono in ("night_owl", "day_sleeper") else 2 if chrono == "shift" else 0,
		actor == partner and npc.get("gender_npc") == 2,
		club in opened,
		nude,
		p["meal_location"] == "cafe" and "cafe" in opened,
		len(w.get("locations", ())),
		school_mask,
		len(places),
		sum(weights),
		mask,
		places.index("beach") if "beach" in places else -1,
		"nudist_beach" in opened,
		len(logs),
		*weights,
		*([0] * (12 - len(weights))),
		*(v for pair in logs for v in pair),
		*([0] * (25 - 2 * len(logs))),
	)
	self.rows[id(npc)] = [i * 44, p, resp, club, campus, 0, old, locked]
