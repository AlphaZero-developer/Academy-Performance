use super::Actor;
use crate::school::Attendance;
use crate::sleep::SleepState;
use crate::time::{is_school_day, DAY};

use super::outcome::{Decision, Kind};

impl Actor<'_> {
	/// Приоритеты повторяют decision() игры. Например, урок может прервать сон.
	pub(super) fn decision(&self, attendance: Attendance, state: &SleepState) -> Decision {
		let now = self.now;
		let day = now.div_euclid(DAY);
		let base = day * DAY;
		let minute = now - base;
		let next_hour = now - minute % 60 + 60;
		let rest = state.rest;
		let known = state.known;
		let debt = state.first.debt;

		if self.locked {
			return Decision::new(Kind::Locked, now + 15, 0);
		}

		if let Some(shift) = self.shift(day) {
			return shift;
		}

		let sleep = self.sleep(now, now + DAY);
		let sleeping = sleep.first().is_some_and(|p| p.0 == now);
		let awake = self.awake_until > now;
		let school_day = self.student && is_school_day(day);
		let severe = known && rest < self.need * 0.30;
		let ready = school_day && attendance.attends && now >= attendance.arrival && !severe;

		if ready
			&& matches!(minute / 60, 8 | 10 | 12 | 14)
			&& (!sleeping || self.responsibility >= 70.0)
			&& self.campus_mask & 1 != 0
		{
			return Decision::new(Kind::Lesson, next_hour, 0);
		}

		if sleeping && !awake {
			return Decision::new(Kind::Sleep, sleep[0].1, 0);
		}

		if !awake && known && (severe || debt >= self.need * 0.65) {
			return Decision::new(
				Kind::Recovery,
				now + (debt * 0.45).clamp(45.0, 180.0) as i64,
				0,
			);
		}

		if self.stay_home {
			return Decision::new(Kind::Home, next_hour, 0);
		}

		if ready && (540..900).contains(&minute) {
			return self.campus_break(base, minute, next_hour);
		}

		if self.hygiene && !awake {
			let start = (self.sleep_start - 30).rem_euclid(DAY);

			if !crate::time::periods(now, now + 1, start, 15).is_empty() {
				return Decision::new(
					Kind::Hygiene,
					now + (start + 15 - minute).rem_euclid(DAY),
					0,
				);
			}
		}

		if minute < 360 && self.chronotype == 0 {
			return Decision::new(Kind::QuietHours, next_hour, 0);
		}

		if school_day
			&& self.club_open
			&& (960..1080).contains(&minute)
			&& self.responsibility >= 65.0
		{
			return Decision::new(Kind::Club, base + 1080, 0);
		}

		let meal = base + self.meal_start;

		if meal <= now && now < meal + self.meal_duration {
			return Decision::new(Kind::Meal, meal + self.meal_duration, self.meal_at_cafe);
		}

		self.leisure(day, school_day, attendance, &sleep)
	}
}
