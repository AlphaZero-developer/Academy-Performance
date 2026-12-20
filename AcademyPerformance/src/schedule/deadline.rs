use super::Actor;
use crate::time::{is_school_day, periods, DAY};

impl Actor<'_> {
	/// Групповые занятия и фактическое решение учитываются позже в Python.
	pub(super) fn deadline(&self, rest: f64, known: bool, debt: f64) -> i64 {
		let now = self.now;
		let hygiene_start = (self.sleep_start - super::HYGIENE_LEAD).rem_euclid(DAY);
		let mut next = now - now.rem_euclid(60) + 60;
		let mut add = |candidate: i64| {
			if candidate > now {
				next = next.min(candidate);
			}
		};

		for (phase, duration) in [
			(self.sleep_start, self.sleep_duration),
			(self.meal_start, self.meal_duration),
			(self.campus_meal_start, self.campus_meal_duration),
			(hygiene_start, super::HYGIENE_DURATION),
		] {
			if phase == hygiene_start && duration == super::HYGIENE_DURATION && !self.hygiene {
				continue;
			}

			for (start, end) in periods(now, now + 60, phase, duration) {
				add(start);
				add(end);
			}
		}

		if self.work_start >= 0 {
			let day = now.div_euclid(DAY);

			for candidate in day - 1..=day + 1 {
				if self.school_days_only && !is_school_day(candidate) {
					continue;
				}

				let start = candidate * DAY + self.work_start;
				add(start);
				add(start + self.work_duration);

				if self.break_minutes != 0 {
					let pause = start + self.work_duration / 30 * 15;
					add(pause);
					add(pause + self.break_minutes);
				}
			}
		}

		if !known {
			add(now + 1);
		} else if !self.locked {
			add(now + 1.max((rest - self.need * crate::sleep::MIN_REST_RATIO).abs() as i64));
			add(
				now
					+ 1.max(
						((debt - self.need * crate::sleep::RECOVERY_DEBT_RATIO).abs() / 1.01) as i64,
					),
			);
		}

		next
	}
}
