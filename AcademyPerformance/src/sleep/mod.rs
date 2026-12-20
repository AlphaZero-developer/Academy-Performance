mod fatigue;
mod history;
mod pressure;

pub(crate) use fatigue::Vitals;
pub(crate) use history::SleepState;

// Границы используются и при выборе занятия, и при поиске следующего обновления.
pub(crate) const MIN_REST_RATIO: f64 = 0.30;
pub(crate) const RECOVERY_DEBT_RATIO: f64 = 0.65;
pub(crate) const MAX_PRESSURE: f64 = 3.0 * crate::time::DAY as f64;
