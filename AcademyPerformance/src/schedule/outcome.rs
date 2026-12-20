/// Числа фиксированы протоколом ap_batch_v1.
#[repr(u8)]
pub(crate) enum Kind {
	Locked = 0,
	WorkBreak = 1,
	Work = 2,
	Lesson = 3,
	Sleep = 4,
	Recovery = 5,
	Home = 6,
	SchoolMeal = 7,
	SchoolBreak = 8,
	Hygiene = 9,
	QuietHours = 10,
	Club = 11,
	Meal = 12,
	Leisure = 13,
}

pub(crate) struct Decision {
	pub kind: Kind,
	pub until: i64,
	pub place: i64,
}

impl Decision {
	pub(super) fn new(kind: Kind, until: i64, place: i64) -> Self {
		Self { kind, until, place }
	}
}
