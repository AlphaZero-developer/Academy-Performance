//! Проверка числового пакета перед расчётом расписания.

use super::layout::request;
use super::Input;
use crate::schedule::{Actor, Draws};

// Компенсация ошибки повторяет sum в CPython 3.12 при неотрицательных весах.
fn total(weights: &[f64]) -> f64 {
	let (mut sum, mut correction) = (0.0, 0.0);
	for &weight in weights {
		let next = sum + weight;
		correction += if sum >= weight {
			(sum - next) + weight
		} else {
			(weight - next) + sum
		};
		sum = next;
	}
	sum + correction
}

pub(crate) fn decode(row: &Input, now: i64) -> Option<Actor<'_>> {
	if row[request::ACTOR_ID] < 1.0
		|| row[request::SLEEP_COUNT] > super::layout::MAX_SLEEP_INTERVALS as f64
		|| row[request::PLACE_COUNT] > super::layout::MAX_PLACES as f64
		|| row[request::UPDATED_AT] > now as f64
		|| row
			.iter()
			.any(|value| !value.is_finite() || value.abs() > 1e12)
	{
		return None;
	}

	// Буфер содержит до 12 весов и до 12 пар границ сна.
	let weights =
		&row[request::WEIGHTS..request::WEIGHTS + row[request::PLACE_COUNT] as usize];
	let weight_sum = if row[request::NATIVE_PACK] == 0.0 {
		row[request::WEIGHT_SUM]
	} else {
		total(weights)
	};
	if weight_sum.abs() > 1e12 {
		return None;
	}
	let sleep_log = row[request::SLEEP_LOG..request::NATIVE_PACK]
		.as_chunks::<2>()
		.0
		.iter()
		.take(row[request::SLEEP_COUNT] as usize)
		.map(|pair| (pair[0] as i64, pair[1] as i64))
		.collect();

	Some(Actor {
		now,
		draws: Draws::for_actor(row[request::ACTOR_ID] as i64),
		last_update: row[request::UPDATED_AT] as i64,
		initial: row[request::INITIAL] != 0.0,
		known_history: row[request::KNOWN_HISTORY] != 0.0,
		pressure: row[request::PRESSURE],
		awake_since: row[request::AWAKE_SINCE] as i64,
		awake_until: row[request::AWAKE_UNTIL] as i64,
		locked: row[request::LOCKED] != 0.0,
		previously_locked: row[request::PREVIOUSLY_LOCKED] != 0.0,
		observed_asleep: row[request::OBSERVED_ASLEEP] != 0.0,
		observed_until: row[request::OBSERVED_UNTIL] as i64,
		precise: row[request::PRECISE] != 0.0,

		need: row[request::SLEEP_NEED],
		sleep_start: row[request::SLEEP_START] as i64,
		sleep_duration: row[request::SLEEP_DURATION] as i64,

		responsibility: row[request::RESPONSIBILITY],
		aggressive: row[request::AGGRESSIVE] != 0.0,
		student: row[request::STUDENT] != 0.0,

		workplaces: row[request::WORKPLACES] as i64,
		work_start: row[request::WORK_START] as i64,
		work_duration: row[request::WORK_DURATION] as i64,
		school_days_only: row[request::SCHOOL_DAYS_ONLY] != 0.0,
		break_minutes: row[request::BREAK_MINUTES] as i64,

		meal_start: row[request::MEAL_START] as i64,
		meal_duration: row[request::MEAL_DURATION] as i64,
		campus_meal_start: row[request::CAMPUS_MEAL_START] as i64,
		campus_meal_duration: row[request::CAMPUS_MEAL_DURATION] as i64,

		attendance_day: row[request::ATTENDANCE_DAY] as i64,
		attending: row[request::ATTENDING] != 0.0,
		arrival: row[request::ARRIVAL] as i64,

		stay_home: row[request::STAY_HOME] != 0.0,
		chronotype: row[request::CHRONOTYPE] as i64,
		hygiene: row[request::HYGIENE] != 0.0,
		club_open: row[request::CLUB_OPEN] != 0.0,
		beach_allowed: row[request::BEACH_ALLOWED] != 0.0,
		meal_at_cafe: row[request::MEAL_AT_CAFE] as i64,

		campus_mask: row[request::CAMPUS_MASK] as i64,
		weight_sum,
		place_mask: row[request::PLACE_MASK] as i64,
		beach_index: row[request::BEACH_INDEX] as i64,
		special_beach_open: row[request::SPECIAL_BEACH_OPEN] != 0.0,
		weights,
		sleep_log,
	})
}
