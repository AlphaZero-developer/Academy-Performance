mod actor;
mod campus;
mod deadline;
mod decision;
mod destination;
mod leisure;
mod outcome;
mod random;
mod windows;
mod work;

use crate::school::Attendance;
use crate::sleep::SleepState;
use crate::time::DAY;
pub(crate) use actor::Actor;
use outcome::Decision;
pub(crate) use random::Draws;

pub(crate) struct Schedule {
	pub sleep: SleepState,
	pub attendance: Attendance,
	pub decision: Decision,
	pub deadline: i64,
}

/// Решение использует первый расчёт, а дедлайн учитывает повторный проход.
pub(crate) fn evaluate(actor: &Actor<'_>) -> Schedule {
	let sleep = actor.advance();
	let attendance = actor.attendance(actor.now.div_euclid(DAY), &sleep.logs, sleep.known);
	let decision = actor.decision(attendance, &sleep);
	let deadline = actor.deadline(sleep.rest, sleep.known, sleep.repeated.debt);
	Schedule {
		sleep,
		attendance,
		decision,
		deadline,
	}
}

// Окно гигиены привязано ко сну и может переходить через полночь.
const HYGIENE_LEAD: i64 = 30;
const HYGIENE_DURATION: i64 = 15;
