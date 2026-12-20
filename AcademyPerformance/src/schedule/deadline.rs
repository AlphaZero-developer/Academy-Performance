use super::Actor;
use crate::time::{is_school_day, periods, DAY};

impl Actor<'_> {
	/// Групповые занятия и фактическое решение учитываются позже в Python.
	pub(super) fn deadline(&self, rest: f64, known: bool, debt: f64) -> i64 {
		let now = self.now;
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
			((self.sleep_start - 30).rem_euclid(DAY), 15),
		] {
			if phase == (self.sleep_start - 30).rem_euclid(DAY) && duration == 15 && !self.hygiene
			{
				continue;
			}

			for (a, b) in periods(now, now + 60, phase, duration) {
				add(a);
				add(b);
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
			add(now + 1.max((rest - self.need * 0.30).abs() as i64));
			add(now + 1.max(((debt - self.need * 0.65).abs() / 1.01) as i64));
		}

		next
	}
}
