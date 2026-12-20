mod calendar;
mod intervals;

pub(crate) use calendar::{is_school_day, DAY};
pub(crate) use intervals::{merge, periods, subtract, total, Intervals};
