"""Доступность мест вычисляется один раз на всё население."""


def _open_set(s, ar, now):
	school = tuple(s.event_of_location_for_school())
	places = tuple(
		dict.fromkeys(
			tuple(s.location_city)
			+ tuple(s.location_shopping_center)
			+ school
			+ (
				"apartament",
				"home",
				"park",
				"cafe",
				"shopping_center",
				"cinema",
				"beach",
				"nudist_beach",
				"temple",
				"library",
				"city_library",
				"gym",
				"martial_arts",
				"product_magazine",
				"hospital",
				"police_interior",
				"stadium",
				"corridor_school",
				"school_class1",
				"school_class2",
				"school_class3",
			)
		)
	)
	context = dict(
		now=now,
		school_locations=school,
		rain=s.is_rain,
		outdoor_locations=s.open_location_for_rain,
		venue_hours=s.rnpc_activity_venue_hours(),
		location_candidates=places,
		available_locations=places,
	)
	return {p for p in places if ar._open(p, now, context)} | ar._PRIVATE
