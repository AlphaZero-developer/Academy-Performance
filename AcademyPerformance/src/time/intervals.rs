//! Все интервалы полуоткрытые. Конец одного периода может совпадать с началом другого.

use super::DAY;
use smallvec::SmallVec;

pub(crate) type Intervals = SmallVec<[(i64, i64); 12]>;

pub(crate) fn merge(mut intervals: Intervals, from: i64, until: i64) -> Intervals {
	intervals.sort_unstable();
	let mut result = Intervals::new();

	for (start, end_minute) in intervals {
		let (start, end_minute) = (start.max(from), end_minute.min(until));

		if start >= end_minute {
			continue;
		}

		if let Some(last) = result.last_mut() {
			if last.1 >= start {
				last.1 = last.1.max(end_minute);
				continue;
			}
		}

		result.push((start, end_minute));
	}

	result
}

pub(crate) fn subtract(intervals: Intervals, mut exclusions: Intervals) -> Intervals {
	exclusions.sort_unstable();
	let mut result = Intervals::new();

	for (mut start, end_minute) in intervals {
		for &(cut_start, cut_end) in &exclusions {
			if cut_end <= start {
				continue;
			}

			if cut_start >= end_minute {
				break;
			}

			if cut_start > start {
				result.push((start, cut_start));
			}
			start = start.max(cut_end);

			if start >= end_minute {
				break;
			}
		}

		if start < end_minute {
			result.push((start, end_minute));
		}
	}

	result
}

/// Учитываем интервалы, начавшиеся до полуночи предыдущего дня.
pub(crate) fn periods(from: i64, until: i64, phase: i64, duration: i64) -> Intervals {
	let mut result = Intervals::new();

	for day in (from - phase - duration).div_euclid(DAY)..=(until - phase).div_euclid(DAY) {
		let start_of_period = day * DAY + phase;
		let (start, end_minute) = (
			from.max(start_of_period),
			until.min(start_of_period + duration),
		);

		if start < end_minute {
			result.push((start, end_minute));
		}
	}
	merge(result, from, until)
}

/// Суммарная длительность за последние сутки.
pub(crate) fn total(intervals: &Intervals, end: i64) -> i64 {
	intervals
		.iter()
		.map(|&(start, end_minute)| (end_minute.min(end) - start.max(end - DAY)).max(0))
		.sum()
}
