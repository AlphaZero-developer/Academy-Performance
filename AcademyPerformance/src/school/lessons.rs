use crate::schedule::Actor;
use crate::time::{is_school_day, merge, subtract, total, Intervals, DAY};

impl Actor<'_> {
	/// Каждый посещённый урок сокращает время сна перед следующим.
	pub(crate) fn exclude_lessons(
		&self,
		from: i64,
		until: i64,
		old: &Intervals,
		credited: &Intervals,
	) -> Intervals {
		let mut exclusions = Intervals::new();

		if !self.student {
			return exclusions;
		}

		let mut history = old.clone();
		history.extend_from_slice(credited);
		history = merge(history, i64::MIN, i64::MAX);

		for day in from.div_euclid(DAY)..=until.div_euclid(DAY) {
			if !is_school_day(day) {
				continue;
			}

			let attendance = self.attendance(day, &history, true);

			if !attendance.attends {
				continue;
			}

			for hour in super::LESSON_HOURS {
				let start = day * DAY + hour * 60;
				let end = start + 60;

				if end <= from || start >= until {
					continue;
				}

				let begin = start.max(attendance.arrival);

				if begin < end
					&& (self.responsibility >= super::WAKE_FOR_CLASS
						|| self.sleep(start, start + 1).is_empty())
					&& total(&history, begin) as f64 >= self.need * crate::sleep::MIN_REST_RATIO
				{
					exclusions.push((begin, end));
					history = subtract(history, smallvec::smallvec![(begin, end)]);
				}
			}
		}

		exclusions
	}
}
