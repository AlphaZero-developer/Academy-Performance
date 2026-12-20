//! Единственное место, где читаются номера полей входной строки ap_npc.py.

use super::Input;
use crate::schedule::{Actor, Draws};

// Компенсация ошибки повторяет sum в CPython 3.12 при неотрицательных весах.
fn total(weights: &[f64]) -> f64 {
	let (mut sum, mut correction) = (0.0, 0.0);
	for &w in weights {
		let next = sum + w;
		correction += if sum >= w {
			(sum - next) + w
		} else {
			(w - next) + sum
		};
		sum = next;
	}
	sum + correction
}

pub(crate) fn decode(row: &Input, now: i64) -> Option<Actor<'_>> {
	if row[0] < 1.0
		|| row[42] > 12.0
		|| row[37] > 12.0
		|| row[1] > now as f64
		|| row
			.iter()
			.any(|value| !value.is_finite() || value.abs() > 1e12)
	{
		return None;
	}

	// Буфер содержит до 12 весов и до 12 пар границ сна.
	let weights = &row[43..43 + row[37] as usize];
	let weight_sum = if row[79] == 0.0 {
		row[38]
	} else {
		total(weights)
	};
	if weight_sum.abs() > 1e12 {
		return None;
	}
	let sleep_log = row[55..79]
		.as_chunks::<2>()
		.0
		.iter()
		.take(row[42] as usize)
		.map(|pair| (pair[0] as i64, pair[1] as i64))
		.collect();

	Some(Actor {
		now,
		draws: Draws::for_actor(row[0] as i64),
		last_update: row[1] as i64,
		initial: row[2] != 0.0,
		known_history: row[3] != 0.0,
		pressure: row[4],
		awake_since: row[5] as i64,
		awake_until: row[6] as i64,
		locked: row[7] != 0.0,
		previously_locked: row[8] != 0.0,
		observed_asleep: row[9] != 0.0,
		observed_until: row[10] as i64,
		precise: row[11] != 0.0,

		need: row[12],
		sleep_start: row[13] as i64,
		sleep_duration: row[14] as i64,

		responsibility: row[15],
		aggressive: row[16] != 0.0,
		student: row[17] != 0.0,

		workplaces: row[35] as i64,
		work_start: row[18] as i64,
		work_duration: row[19] as i64,
		school_days_only: row[20] != 0.0,
		break_minutes: row[21] as i64,

		meal_start: row[22] as i64,
		meal_duration: row[23] as i64,
		campus_meal_start: row[24] as i64,
		campus_meal_duration: row[25] as i64,

		attendance_day: row[26] as i64,
		attending: row[27] != 0.0,
		arrival: row[28] as i64,

		stay_home: row[29] != 0.0,
		chronotype: row[30] as i64,
		hygiene: row[31] != 0.0,
		club_open: row[32] != 0.0,
		beach_allowed: row[33] != 0.0,
		meal_at_cafe: row[34] as i64,

		campus_mask: row[36] as i64,
		weight_sum,
		place_mask: row[39] as i64,
		beach_index: row[40] as i64,
		special_beach_open: row[41] != 0.0,
		weights,
		sleep_log,
	})
}
