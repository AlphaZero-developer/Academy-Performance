use crate::schedule::Actor;
use crate::time::{total, Intervals, DAY};

/// Значения соответствуют таблице _REASONS в адаптере.
#[derive(Default, Copy, Clone)]
#[repr(i8)]
pub(crate) enum ArrivalReason {
	Saved = -1,
	#[default]
	Regular = 0,
	Late = 1,
	Recovery = 2,
	Overslept = 3,
	Skipped = 4,
}

#[derive(Default, Copy, Clone)]
pub(crate) struct Attendance {
	pub attends: bool,
	pub arrival: i64,
	pub planned: i64,
	pub reason: ArrivalReason,
	pub rest: i64,
	pub chance: f64,
}

// Опоздание округляется до ближайшей следующей четверти часа.
const DELAY_STEP: i64 = 15;
const HIGH_RESPONSIBILITY: f64 = 80.0;

impl Actor<'_> {
	/// Повторное обращение в тот же день сохраняет ранее выбранное время прихода.
	pub(crate) fn attendance(&self, day: i64, logs: &Intervals, known: bool) -> Attendance {
		if self.attendance_day == day {
			return Attendance {
				attends: self.attending,
				arrival: self.arrival,
				reason: ArrivalReason::Saved,
				..Attendance::default()
			};
		}

		let start = day * DAY + super::START;
		let rest = total(logs, start);
		let responsibility = self.responsibility;
		let mut chance = if responsibility >= HIGH_RESPONSIBILITY {
			0.97 + (responsibility - HIGH_RESPONSIBILITY) * 0.001
		} else {
			0.45 + responsibility * 0.0055
		};

		if self.aggressive {
			chance -= 0.18 * (1.0 - responsibility / 125.0);
		}
		chance = chance.clamp(0.12, 0.99);
		let attends = self.draws.unit(&format!("attendance:{day}")) < chance;

		let mut late_chance = if responsibility >= HIGH_RESPONSIBILITY {
			0.03 + (100.0 - responsibility) * 0.0025
		} else {
			0.10 + (100.0 - responsibility) * 0.006
		};

		if self.aggressive {
			late_chance += 0.12 * (1.25 - responsibility / 100.0);
		}

		let delayed = self.draws.unit(&format!("late-choice:{day}")) < late_chance;
		let mut delay = 0;

		if delayed {
			let max_delay = DELAY_STEP + ((100.0 - responsibility) * 1.2) as i64;
			delay = DELAY_STEP.max(
				(self.draws.unit(&format!("late-minutes:{day}")) * max_delay as f64
					/ DELAY_STEP as f64
					+ 1.0) as i64
					* DELAY_STEP,
			);
		}

		let planned = start + delay;
		let mut arrival = planned;
		let mut reason = if delayed {
			ArrivalReason::Late
		} else {
			ArrivalReason::Regular
		};

		if known && (rest as f64) / self.need < crate::sleep::MIN_REST_RATIO {
			let recovery = ((self.need * 0.40 - rest as f64) * 0.75).clamp(30.0, 180.0);
			arrival = arrival.max(
				start + (recovery / DELAY_STEP as f64).ceil() as i64 * DELAY_STEP + DELAY_STEP,
			);
			reason = ArrivalReason::Recovery;
		}

		if responsibility < super::WAKE_FOR_CLASS {
			if let Some(&(begin, end)) = self.sleep(start, start + DAY).first() {
				if begin == start {
					arrival = arrival.max(end + DELAY_STEP);
					reason = ArrivalReason::Overslept;
				}
			}
		}

		Attendance {
			attends,
			arrival,
			planned,
			reason: if attends {
				reason
			} else {
				ArrivalReason::Skipped
			},
			rest,
			chance,
		}
	}
}
