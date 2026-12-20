pub(crate) const DAY: i64 = 24 * 60;

/// В игровом месяце четыре недели. Два учебных дня всегда выходные.
pub(crate) fn is_school_day(day: i64) -> bool {
	let day_in_month = day.rem_euclid(28);
	day_in_month % 7 < 5 && !matches!(day_in_month, 18 | 21)
}
