"""Порядок числовых полей должен совпадать с Rust ffi/layout.rs."""

import struct

ABI_VERSION = 12
MAX_PLACES = 12
MAX_SLEEP_INTERVALS = 12
UNKNOWN_DAY = -999_999


class Request:
	ACTOR_ID = 0
	UPDATED_AT = 1
	INITIAL = 2
	KNOWN_HISTORY = 3
	PRESSURE = 4
	AWAKE_SINCE = 5
	AWAKE_UNTIL = 6
	LOCKED = 7
	PREVIOUSLY_LOCKED = 8
	OBSERVED_ASLEEP = 9
	OBSERVED_UNTIL = 10
	PRECISE = 11
	SLEEP_NEED = 12
	SLEEP_START = 13
	SLEEP_DURATION = 14
	RESPONSIBILITY = 15
	AGGRESSIVE = 16
	STUDENT = 17
	WORK_START = 18
	WORK_DURATION = 19
	SCHOOL_DAYS_ONLY = 20
	BREAK_MINUTES = 21
	MEAL_START = 22
	MEAL_DURATION = 23
	CAMPUS_MEAL_START = 24
	CAMPUS_MEAL_DURATION = 25
	ATTENDANCE_DAY = 26
	ATTENDING = 27
	ARRIVAL = 28
	STAY_HOME = 29
	CHRONOTYPE = 30
	HYGIENE = 31
	CLUB_OPEN = 32
	BEACH_ALLOWED = 33
	MEAL_AT_CAFE = 34
	WORKPLACES = 35
	CAMPUS_MASK = 36
	PLACE_COUNT = 37
	WEIGHT_SUM = 38
	PLACE_MASK = 39
	BEACH_INDEX = 40
	SPECIAL_BEACH_OPEN = 41
	SLEEP_COUNT = 42
	WEIGHTS = 43
	SLEEP_LOG = 55
	NATIVE_PACK = 79
	WIDTH = 80


class Response:
	PRESSURE = 0
	DEBT = 1
	FATIGUE = 2
	REPEATED_DEBT = 3
	REPEATED_FATIGUE = 4
	KNOWN_HISTORY = 5
	ATTENDS = 6
	ARRIVAL = 7
	PLANNED_ARRIVAL = 8
	REASON = 9
	REST = 10
	CHANCE = 11
	KIND = 12
	UNTIL = 13
	PLACE = 14
	DEADLINE = 15
	SLEEP_COUNT = 16
	SLEEP_LOG = 17
	INTEGER_MASK = 41
	REPEATED_INTEGER_MASK = 42
	VALID = 43
	WIDTH = 44


class Kind:
	LOCKED = 0
	WORK_BREAK = 1
	WORK = 2
	LESSON = 3
	SLEEP = 4
	RECOVERY = 5
	HOME = 6
	SCHOOL_MEAL = 7
	SCHOOL_BREAK = 8
	HYGIENE = 9
	QUIET_HOURS = 10
	CLUB = 11
	MEAL = 12
	LEISURE = 13


# Локальная строка Batch.rows. Ссылки на объекты Python не попадают в Rayon.
class Row:
	OFFSET = 0
	PROFILE = 1
	RESPONSIBILITY = 2
	CLUB = 3
	CAMPUS = 4
	PHASE = 5
	PREVIOUS = 6
	LOCKED = 7


_ROW = struct.Struct(f"={Request.WIDTH}d")
_HOME = "apartament"
_CAMPUS = ("corridor_school", "library", "join_school", "canteen")

_KEYS = tuple(
	"""sleep_log preferred_places place_weights beach sleep_need sleep_start sleep_duration
 meal_start meal_duration school_meal_start school_meal_duration updated_at sleep_pressure
 awake_since awake_until known_history observed locked asleep until attendance policy_version
 day attend arrival chronotype night_owl day_sleeper shift character_trait Агрессивный
 is_this_teacher is_this_milf common_cold is_ill meal_location cafe nudist_beach work
 start end school_days break_minutes locations""".split()
)
_LOCKS = (
	"story_activity_lock",
	"activity_locked",
	"moving_to_location",
	"is_moving",
	"date_in_progress",
	"in_event",
	"event_locked",
)
