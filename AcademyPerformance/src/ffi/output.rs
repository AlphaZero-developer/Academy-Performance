//! Номера выходных полей соответствуют Batch.advance, decision и next_update.

use super::Output;
use crate::schedule::Schedule;

const VALID: usize = 43;

pub(crate) fn invalidate(row: &mut Output) {
	row[VALID] = 0.0;
}

pub(crate) fn write(row: &mut Output, result: Schedule) {
	let Schedule {
		sleep,
		attendance,
		decision,
		deadline,
	} = result;

	// Слишком длинную историю целиком пересчитает Python.
	if sleep.logs.len() > 12 {
		return;
	}

	row[0] = sleep.first.pressure;
	row[1] = sleep.first.debt;
	row[2] = sleep.first.fatigue;
	row[3] = sleep.repeated.debt;
	row[4] = sleep.repeated.fatigue;
	row[5] = u8::from(sleep.known) as f64;

	row[6] = u8::from(attendance.attends) as f64;
	row[7] = attendance.arrival as f64;
	row[8] = attendance.planned as f64;
	row[9] = attendance.reason as i8 as f64;
	row[10] = attendance.rest as f64;
	row[11] = attendance.chance;

	row[12] = decision.kind as u8 as f64;
	row[13] = decision.until as f64;
	row[14] = decision.place as f64;
	row[15] = deadline as f64;

	row[16] = sleep.logs.len() as f64;

	for (pair, (start, end)) in row[17..41]
		.as_chunks_mut::<2>()
		.0
		.iter_mut()
		.zip(sleep.logs)
	{
		pair[0] = start as f64;
		pair[1] = end as f64;
	}
	row[41] = sleep.first.integer_mask as f64;
	row[42] = sleep.repeated.integer_mask as f64;
	row[VALID] = 1.0;
}
