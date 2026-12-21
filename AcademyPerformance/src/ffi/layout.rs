//! ABI 5. Смещения заданы в элементах f64, а не в байтах.
//! Проверьте соответствие bridge/layout.py командой python AcademyPerformance/tests/layout.py.

pub(crate) const ABI_VERSION: i32 = 12;
pub(crate) const MAX_ROWS: usize = 1_000_000;
pub(crate) const MAX_SLEEP_INTERVALS: usize = 12;
pub(crate) const MAX_PLACES: usize = 12;
pub(crate) const UNKNOWN_DAY: f64 = -999_999.0;

pub(crate) mod request {
	pub const ACTOR_ID: usize = 0;
	pub const UPDATED_AT: usize = 1;
	pub const INITIAL: usize = 2;
	pub const KNOWN_HISTORY: usize = 3;
	pub const PRESSURE: usize = 4;
	pub const AWAKE_SINCE: usize = 5;
	pub const AWAKE_UNTIL: usize = 6;
	pub const LOCKED: usize = 7;
	pub const PREVIOUSLY_LOCKED: usize = 8;
	pub const OBSERVED_ASLEEP: usize = 9;
	pub const OBSERVED_UNTIL: usize = 10;
	pub const PRECISE: usize = 11;
	pub const SLEEP_NEED: usize = 12;
	pub const SLEEP_START: usize = 13;
	pub const SLEEP_DURATION: usize = 14;
	pub const RESPONSIBILITY: usize = 15;
	pub const AGGRESSIVE: usize = 16;
	pub const STUDENT: usize = 17;
	pub const WORK_START: usize = 18;
	pub const WORK_DURATION: usize = 19;
	pub const SCHOOL_DAYS_ONLY: usize = 20;
	pub const BREAK_MINUTES: usize = 21;
	pub const MEAL_START: usize = 22;
	pub const MEAL_DURATION: usize = 23;
	pub const CAMPUS_MEAL_START: usize = 24;
	pub const CAMPUS_MEAL_DURATION: usize = 25;
	pub const ATTENDANCE_DAY: usize = 26;
	pub const ATTENDING: usize = 27;
	pub const ARRIVAL: usize = 28;
	pub const STAY_HOME: usize = 29;
	pub const CHRONOTYPE: usize = 30;
	pub const HYGIENE: usize = 31;
	pub const CLUB_OPEN: usize = 32;
	pub const BEACH_ALLOWED: usize = 33;
	pub const MEAL_AT_CAFE: usize = 34;
	pub const WORKPLACES: usize = 35;
	pub const CAMPUS_MASK: usize = 36;
	pub const PLACE_COUNT: usize = 37;
	pub const WEIGHT_SUM: usize = 38;
	pub const PLACE_MASK: usize = 39;
	pub const BEACH_INDEX: usize = 40;
	pub const SPECIAL_BEACH_OPEN: usize = 41;
	pub const SLEEP_COUNT: usize = 42;
	pub const WEIGHTS: usize = 43;
	pub const SLEEP_LOG: usize = 55;
	pub const NATIVE_PACK: usize = 79;
	pub const WIDTH: usize = 80;
}

pub(crate) mod response {
	pub const PRESSURE: usize = 0;
	pub const DEBT: usize = 1;
	pub const FATIGUE: usize = 2;
	pub const REPEATED_DEBT: usize = 3;
	pub const REPEATED_FATIGUE: usize = 4;
	pub const KNOWN_HISTORY: usize = 5;
	pub const ATTENDS: usize = 6;
	pub const ARRIVAL: usize = 7;
	pub const PLANNED_ARRIVAL: usize = 8;
	pub const REASON: usize = 9;
	pub const REST: usize = 10;
	pub const CHANCE: usize = 11;
	pub const KIND: usize = 12;
	pub const UNTIL: usize = 13;
	pub const PLACE: usize = 14;
	pub const DEADLINE: usize = 15;
	pub const SLEEP_COUNT: usize = 16;
	pub const SLEEP_LOG: usize = 17;
	pub const INTEGER_MASK: usize = 41;
	pub const REPEATED_INTEGER_MASK: usize = 42;
	pub const VALID: usize = 43;
	pub const WIDTH: usize = 44;
}

// Позиции в кортеже _KEYS. Это индексы объектов Python, не смещения в строке.
pub(crate) mod key {
	pub const SLEEP_LOG: isize = 0;
	pub const PREFERRED_PLACES: isize = 1;
	pub const PLACE_WEIGHTS: isize = 2;
	pub const BEACH: isize = 3;
	pub const SLEEP_NEED: isize = 4;
	pub const SLEEP_START: isize = 5;
	pub const SLEEP_DURATION: isize = 6;
	pub const MEAL_START: isize = 7;
	pub const MEAL_DURATION: isize = 8;
	pub const SCHOOL_MEAL_START: isize = 9;
	pub const SCHOOL_MEAL_DURATION: isize = 10;
	pub const UPDATED_AT: isize = 11;
	pub const SLEEP_PRESSURE: isize = 12;
	pub const AWAKE_SINCE: isize = 13;
	pub const AWAKE_UNTIL: isize = 14;
	pub const KNOWN_HISTORY: isize = 15;
	pub const OBSERVED: isize = 16;
	pub const LOCKED: isize = 17;
	pub const ASLEEP: isize = 18;
	pub const UNTIL: isize = 19;
	pub const ATTENDANCE: isize = 20;
	pub const POLICY_VERSION: isize = 21;
	pub const DAY: isize = 22;
	pub const ATTEND: isize = 23;
	pub const ARRIVAL: isize = 24;
	pub const CHRONOTYPE: isize = 25;
	pub const NIGHT_OWL: isize = 26;
	pub const DAY_SLEEPER: isize = 27;
	pub const SHIFT: isize = 28;
	pub const CHARACTER_TRAIT: isize = 29;
	pub const AGGRESSIVE: isize = 30;
	pub const IS_THIS_TEACHER: isize = 31;
	pub const IS_THIS_MILF: isize = 32;
	pub const COMMON_COLD: isize = 33;
	pub const IS_ILL: isize = 34;
	pub const MEAL_LOCATION: isize = 35;
	pub const CAFE: isize = 36;
	pub const NUDIST_BEACH: isize = 37;
	pub const WORK: isize = 38;
	pub const START: isize = 39;
	pub const END: isize = 40;
	pub const SCHOOL_DAYS: isize = 41;
	pub const BREAK_MINUTES: isize = 42;
	pub const LOCATIONS: isize = 43;
	pub const COUNT: isize = 44;
}
