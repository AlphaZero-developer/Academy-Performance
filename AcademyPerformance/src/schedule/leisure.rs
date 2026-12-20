use super::{
	outcome::{Decision, Kind},
	Actor,
};
use crate::school::Attendance;
use crate::time::{Intervals, DAY};

// Номер блока входит в метку детерминированного выбора места.
const BLOCKS: [i64; 8] = [0, 360, 540, 720, 840, 1080, 1260, DAY];

impl Actor<'_> {
	/// Свободное время прерывают еда, приход в школу, сон и начало работы.
	pub(super) fn leisure(
		&self,
		day: i64,
		school_day: bool,
		attendance: Attendance,
		sleep: &Intervals,
	) -> Decision {
		let now = self.now;
		let base = day * DAY;
		let minute = now - base;
		let meal = base + self.meal_start;
		let block = BLOCKS.partition_point(|&k| k <= minute) - 1;
		let place = self.destination(day, block);

		let mut until = base + BLOCKS[block + 1];

		if meal > now {
			until = until.min(meal);
		}

		if school_day
			&& attendance.attends
			&& now < attendance.arrival
			&& attendance.arrival < base + crate::school::END
		{
			until = until.min(attendance.arrival);
		}

		for intervals in [sleep, &self.work(now, now + DAY)] {
			for &(start, _) in intervals {
				if start > now {
					until = until.min(start);
				}
			}
			until = until.max(now + 1);
		}

		Decision::new(Kind::Leisure, until, place)
	}
}
