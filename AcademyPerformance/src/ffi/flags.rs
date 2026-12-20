//! Заполнение признаков из резидентной анкеты. Поля работы нормализует сама игра.
use super::layout::{key, request};
use super::{python::*, Input};

const MIN_SHIFT_FOR_BREAK: f64 = 6.0 * 60.0;
const DEFAULT_BREAK: f64 = 30.0;

/// # Safety
/// keys содержит имена и литералы bridge/layout.py. Все три словаря заимствованы
/// у кортежа записи на время вызова под GIL. Для упакованных страниц путь запрещён.
pub(super) unsafe fn read(
	npc: Obj,
	profile: Obj,
	keys: Obj,
	opened: Obj,
	row: &mut Input,
) -> Option<()> {
	let lookup = |i| PyTuple_GetItem(keys, i);
	let field = |obj, i| PyDict_GetItem(obj, lookup(i));
	let equals =
		|obj: Obj, i| !obj.is_null() && PyObject_RichCompareBool(obj, lookup(i), PY_EQ) == 1;
	let npc_flag = |i| truth(field(npc, i));
	let chronotype = field(profile, key::CHRONOTYPE);
	row[request::CHRONOTYPE] =
		if equals(chronotype, key::NIGHT_OWL) || equals(chronotype, key::DAY_SLEEPER) {
			1.0
		} else if equals(chronotype, key::SHIFT) {
			2.0
		} else {
			0.0
		};
	row[request::AGGRESSIVE] =
		u8::from(equals(field(npc, key::CHARACTER_TRAIT), key::AGGRESSIVE)) as f64;
	row[request::STUDENT] =
		u8::from(!npc_flag(key::IS_THIS_TEACHER) && !npc_flag(key::IS_THIS_MILF)) as f64;
	row[request::STAY_HOME] = u8::from(
		npc_flag(key::COMMON_COLD) || npc_flag(key::IS_ILL) || row[request::STAY_HOME] != 0.0,
	) as f64;
	row[request::MEAL_AT_CAFE] = u8::from(
		equals(field(profile, key::MEAL_LOCATION), key::CAFE)
			&& PySet_Contains(opened, lookup(key::CAFE)) == 1,
	) as f64;
	row[request::SPECIAL_BEACH_OPEN] =
		u8::from(PySet_Contains(opened, lookup(key::NUDIST_BEACH)) == 1) as f64;
	// У неработающего NPC обнуляем след предыдущей строки из повторного буфера.
	row[request::WORK_START] = -1.0;
	row[request::WORK_DURATION] = 0.0;
	row[request::SCHOOL_DAYS_ONLY] = 0.0;
	row[request::BREAK_MINUTES] = 0.0;
	row[request::WORKPLACES] = 0.0;
	let work = field(profile, key::WORK);
	if truth(work) {
		let start = num(field(work, key::START))?;
		let end = num(field(work, key::END))?;
		let duration = if end > start {
			end - start
		} else {
			crate::time::DAY as f64 + end - start
		};
		let places = field(work, key::LOCATIONS);
		if duration <= 0.0 || duration > crate::time::DAY as f64 || places.is_null() {
			return None;
		}
		row[request::WORK_START] = start;
		row[request::WORK_DURATION] = duration;
		row[request::SCHOOL_DAYS_ONLY] = u8::from(truth(field(work, key::SCHOOL_DAYS))) as f64;
		if duration >= MIN_SHIFT_FOR_BREAK {
			row[request::BREAK_MINUTES] =
				num(field(work, key::BREAK_MINUTES)).unwrap_or(DEFAULT_BREAK);
		}
		row[request::WORKPLACES] = PyTuple_Size(places) as f64;
	}
	Some(())
}
