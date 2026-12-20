use super::{
	outcome::{Decision, Kind},
	Actor,
};
use crate::time::{is_school_day, DAY};

impl Actor<'_> {
	/// Ночная смена может начаться в предыдущие игровые сутки.
	pub(super) fn shift(&self, day: i64) -> Option<Decision> {
		let now = self.now;

		if self.work_start >= 0 {
			for day_index in [day - 1, day] {
				let start = day_index * DAY + self.work_start;
				let end = start + self.work_duration;

				if start <= now && now < end && (!self.school_days_only || is_school_day(day_index))
				{
					// Выбор места смены повторяет work_at() для нескольких филиалов.
					let place = if self.workplaces > 1 {
						(self.draws.unit("workplace") * self.workplaces as f64) as i64 % self.workplaces
					} else {
						0
					};
					let pause = start + (end - start) / 30 * 15;

					if pause <= now && now < pause + self.break_minutes {
						return Some(Decision::new(
							Kind::WorkBreak,
							pause + self.break_minutes,
							place,
						));
					}

					return Some(Decision::new(
						Kind::Work,
						if now < pause { pause } else { end },
						place,
					));
				}
			}
		}

		None
	}
}
