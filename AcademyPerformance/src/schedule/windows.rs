use super::Actor;
use crate::time::{is_school_day, periods, Intervals, DAY};

impl Actor<'_> {
	pub(crate) fn sleep(&self, from: i64, until: i64) -> Intervals {
		periods(from, until, self.sleep_start, self.sleep_duration)
	}

	pub(crate) fn work(&self, from: i64, until: i64) -> Intervals {
		if self.work_start < 0 {
			return Intervals::new();
		}

		let mut shifts = periods(from, until, self.work_start, self.work_duration);

		if self.school_days_only {
			shifts.retain(|shift| is_school_day(shift.0.div_euclid(DAY)));
		}
		shifts
	}
}
