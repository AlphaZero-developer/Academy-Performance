"""Порядок числовых полей должен совпадать с Rust ffi/input.rs."""

import struct

_ROW = struct.Struct("=80d")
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
