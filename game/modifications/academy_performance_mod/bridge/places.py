"""Доступность мест вычисляется один раз на всё население."""


def _open_set(store, ar, now):
	school = tuple(store.event_of_location_for_school())
	places = tuple(
		dict.fromkeys(
			tuple(store.location_city)
			+ tuple(store.location_shopping_center)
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
		rain=store.is_rain,
		outdoor_locations=store.open_location_for_rain,
		venue_hours=store.rnpc_activity_venue_hours(),
		location_candidates=places,
		available_locations=places,
	)
	return {place for place in places if ar._open(place, now, context)} | ar._PRIVATE
