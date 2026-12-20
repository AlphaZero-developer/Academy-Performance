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

		let start = day * DAY + 480;
		let rest = total(logs, start);
		let responsibility = self.responsibility;
		let mut chance = if responsibility >= 80.0 {
			0.97 + (responsibility - 80.0) * 0.001
		} else {
			0.45 + responsibility * 0.0055
		};

		if self.aggressive {
			chance -= 0.18 * (1.0 - responsibility / 125.0);
		}
		chance = chance.clamp(0.12, 0.99);
		let attends = self.draws.unit(&format!("attendance:{day}")) < chance;

		let mut late_chance = if responsibility >= 80.0 {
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
			let max = 15 + ((100.0 - responsibility) * 1.2) as i64;
			delay = 15.max(
				(self.draws.unit(&format!("late-minutes:{day}")) * max as f64 / 15.0 + 1.0) as i64
					* 15,
			);
		}

		let planned = start + delay;
		let mut arrival = planned;
		let mut reason = if delayed {
			ArrivalReason::Late
		} else {
			ArrivalReason::Regular
		};

		if known && (rest as f64) / self.need < 0.30 {
			let recovery = ((self.need * 0.40 - rest as f64) * 0.75).clamp(30.0, 180.0);
			arrival = arrival.max(start + (recovery / 15.0).ceil() as i64 * 15 + 15);
			reason = ArrivalReason::Recovery;
		}

		if responsibility < 70.0 {
			if let Some(&(begin, end)) = self.sleep(start, start + DAY).first() {
				if begin == start {
					arrival = arrival.max(end + 15);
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
