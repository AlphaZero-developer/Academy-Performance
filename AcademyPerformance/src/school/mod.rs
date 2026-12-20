mod attendance;
mod lessons;

pub(crate) use attendance::Attendance;

// Расписание задаёт часы начала уроков. Время в остальных полях — минуты.
pub(crate) const LESSON_HOURS: [i64; 4] = [8, 10, 12, 14];
pub(crate) const START: i64 = LESSON_HOURS[0] * 60;
pub(crate) const FIRST_BREAK: i64 = START + 60;
pub(crate) const END: i64 = 15 * 60;
pub(crate) const WAKE_FOR_CLASS: f64 = 70.0;
