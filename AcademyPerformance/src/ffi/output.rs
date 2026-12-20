//! Номера выходных полей соответствуют Batch.advance, decision и next_update.

use super::layout::response;
use super::Output;
use crate::schedule::Schedule;

pub(crate) fn invalidate(row: &mut Output) {
	row[response::VALID] = 0.0;
}

pub(crate) fn write(row: &mut Output, result: Schedule) {
	let Schedule {
		sleep,
		attendance,
		decision,
		deadline,
	} = result;

	// Слишком длинную историю целиком пересчитает Python.
	if sleep.logs.len() > super::layout::MAX_SLEEP_INTERVALS {
		return;
	}

	row[response::PRESSURE] = sleep.first.pressure;
	row[response::DEBT] = sleep.first.debt;
	row[response::FATIGUE] = sleep.first.fatigue;
	row[response::REPEATED_DEBT] = sleep.repeated.debt;
	row[response::REPEATED_FATIGUE] = sleep.repeated.fatigue;
	row[response::KNOWN_HISTORY] = u8::from(sleep.known) as f64;

	row[response::ATTENDS] = u8::from(attendance.attends) as f64;
	row[response::ARRIVAL] = attendance.arrival as f64;
	row[response::PLANNED_ARRIVAL] = attendance.planned as f64;
	row[response::REASON] = attendance.reason as i8 as f64;
	row[response::REST] = attendance.rest as f64;
	row[response::CHANCE] = attendance.chance;

	row[response::KIND] = decision.kind as u8 as f64;
	row[response::UNTIL] = decision.until as f64;
	row[response::PLACE] = decision.place as f64;
	row[response::DEADLINE] = deadline as f64;

	row[response::SLEEP_COUNT] = sleep.logs.len() as f64;

	for (pair, (start, end)) in row[response::SLEEP_LOG..response::INTEGER_MASK]
		.as_chunks_mut::<2>()
		.0
		.iter_mut()
		.zip(sleep.logs)
	{
		pair[0] = start as f64;
		pair[1] = end as f64;
	}
	row[response::INTEGER_MASK] = sleep.first.integer_mask as f64;
	row[response::REPEATED_INTEGER_MASK] = sleep.repeated.integer_mask as f64;
	row[response::VALID] = 1.0;
}
