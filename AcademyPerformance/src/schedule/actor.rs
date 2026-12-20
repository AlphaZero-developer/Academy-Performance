use super::random::Draws;
use crate::time::Intervals;

/// Неизменяемый снимок одного NPC. Веса читаются прямо из входного буфера.
pub(crate) struct Actor<'a> {
	pub now: i64,
	pub draws: Draws,
	pub last_update: i64,
	pub initial: bool,
	pub known_history: bool,
	pub pressure: f64,
	pub awake_since: i64,
	pub awake_until: i64,
	pub locked: bool,
	pub previously_locked: bool,
	pub observed_asleep: bool,
	pub observed_until: i64,
	pub precise: bool,

	pub need: f64,
	pub sleep_start: i64,
	pub sleep_duration: i64,

	pub responsibility: f64,
	pub aggressive: bool,
	pub student: bool,

	pub workplaces: i64,
	pub work_start: i64,
	pub work_duration: i64,
	pub school_days_only: bool,
	pub break_minutes: i64,

	pub meal_start: i64,
	pub meal_duration: i64,
	pub campus_meal_start: i64,
	pub campus_meal_duration: i64,

	pub attendance_day: i64,
	pub attending: bool,
	pub arrival: i64,

	pub stay_home: bool,
	pub chronotype: i64,
	pub hygiene: bool,
	pub club_open: bool,
	pub beach_allowed: bool,
	pub meal_at_cafe: i64,

	pub campus_mask: i64,
	pub weight_sum: f64,
	pub place_mask: i64,
	pub beach_index: i64,
	pub special_beach_open: bool,
	pub weights: &'a [f64],
	pub sleep_log: Intervals,
}
