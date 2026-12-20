//! Быстрое чтение нормализованных записей CPython 3.12 под GIL.
//! Заимствованные объекты существуют только до возврата в Python.
use super::layout::{key, request};
use super::python::*;
use super::Input;

/// Границы интервалов передаются без округления.
///
/// # Safety
/// logs указывает на список Python, которым владеет состояние до конца пакета под GIL.
unsafe fn history(logs: Obj, row: &mut Input) -> Option<()> {
	let count = PyList_Size(logs);
	if !(0..=super::layout::MAX_SLEEP_INTERVALS as isize).contains(&count) {
		return None;
	}
	row[request::SLEEP_COUNT] = count as f64;
	for i in 0..count {
		let pair = PyList_GetItem(logs, i);
		if pair.is_null() {
			return None;
		}
		let start = num(PyTuple_GetItem(pair, 0))?;
		let end = num(PyTuple_GetItem(pair, 1))?;
		if start >= end || start.fract() != 0.0 || end.fract() != 0.0 {
			return None;
		}
		let offset = request::SLEEP_LOG + i as usize * 2;
		row[offset] = start;
		row[offset + 1] = end;
	}
	Some(())
}

/// # Safety
/// places, weights и opened — кортеж, словарь и множество под GIL.
/// Ключ beach заимствован из проверенного кортежа имён.
unsafe fn leisure(
	places: Obj,
	weights: Obj,
	opened: Obj,
	beach: Obj,
	row: &mut Input,
) -> Option<()> {
	let n = PyTuple_Size(places);
	if !(0..=super::layout::MAX_PLACES as isize).contains(&n) {
		return None;
	}
	row[request::PLACE_COUNT] = n as f64;
	row[request::BEACH_INDEX] = -1.0;
	let mut mask = 0;
	for i in 0..n {
		let place = PyTuple_GetItem(places, i);
		if place.is_null() {
			return None;
		}
		let mut weight = num(PyDict_GetItem(weights, place))?.max(0.05);
		if PyUnicode_Compare(place, beach) == 0 {
			row[request::BEACH_INDEX] = i as f64;
			if row[request::BEACH_ALLOWED] != 0.0 {
				weight = weight.max(3.2);
			}
		}
		if PySet_Contains(opened, place) == 1 {
			mask |= 1 << i;
		}
		row[request::WEIGHTS + i as usize] = weight;
	}
	row[request::WEIGHT_SUM] = 0.0;
	row[request::PLACE_MASK] = mask as f64;
	Some(())
}

/// # Safety
/// Владелец записи и кортежа из 44 ключей удерживает их под GIL до возврата.
unsafe fn fill(record: Obj, keys: Obj, opened: Obj, row: &mut Input) -> Option<()> {
	let old = PyTuple_GetItem(record, 0);
	let profile = PyTuple_GetItem(record, 1);
	if old.is_null() || profile.is_null() {
		return None;
	}
	let npc = PyTuple_GetItem(record, 2);
	if npc.is_null() {
		return None;
	}
	super::flags::read(npc, profile, keys, opened, row)?;
	let field = |dict: Obj, key_index| PyDict_GetItem(dict, PyTuple_GetItem(keys, key_index));
	let logs = field(old, key::SLEEP_LOG);
	let places = field(profile, key::PREFERRED_PLACES);
	let weights = field(profile, key::PLACE_WEIGHTS);
	if logs.is_null() || places.is_null() || weights.is_null() {
		return None;
	}
	history(logs, row)?;
	leisure(
		places,
		weights,
		opened,
		PyTuple_GetItem(keys, key::BEACH),
		row,
	)?;
	for (column, key_index) in [
		(request::SLEEP_NEED, key::SLEEP_NEED),
		(request::SLEEP_START, key::SLEEP_START),
		(request::SLEEP_DURATION, key::SLEEP_DURATION),
		(request::MEAL_START, key::MEAL_START),
		(request::MEAL_DURATION, key::MEAL_DURATION),
		(request::CAMPUS_MEAL_START, key::SCHOOL_MEAL_START),
		(request::CAMPUS_MEAL_DURATION, key::SCHOOL_MEAL_DURATION),
	] {
		row[column] = num(field(profile, key_index))?;
	}
	for (column, key_index) in [
		(request::UPDATED_AT, key::UPDATED_AT),
		(request::PRESSURE, key::SLEEP_PRESSURE),
		(request::AWAKE_SINCE, key::AWAKE_SINCE),
		(request::AWAKE_UNTIL, key::AWAKE_UNTIL),
	] {
		row[column] = num(field(old, key_index))?;
	}
	row[request::KNOWN_HISTORY] = truth(field(old, key::KNOWN_HISTORY)) as u8 as f64;
	let observed = field(old, key::OBSERVED);
	if observed.is_null() {
		return None;
	}
	row[request::PREVIOUSLY_LOCKED] = truth(field(observed, key::LOCKED)) as u8 as f64;
	row[request::OBSERVED_ASLEEP] = truth(field(observed, key::ASLEEP)) as u8 as f64;
	row[request::OBSERVED_UNTIL] = num(field(observed, key::UNTIL))?;
	let attendance = field(old, key::ATTENDANCE);
	row[request::ATTENDANCE_DAY] = super::layout::UNKNOWN_DAY;
	if !attendance.is_null()
		&& truth(attendance)
		&& num(field(attendance, key::POLICY_VERSION))? == 2.0
	{
		row[request::ATTENDANCE_DAY] = num(field(attendance, key::DAY))?;
		row[request::ATTENDING] = truth(field(attendance, key::ATTEND)) as u8 as f64;
		row[request::ARRIVAL] = num(field(attendance, key::ARRIVAL))?;
	}
	Some(())
}

/// Заполняет строки с флагом NATIVE_PACK. Неподдерживаемые записи получат нулевой ID.
///
/// # Safety
/// PyDLL держит GIL. records содержит неизменяемые на время вызова тройки словарей.
/// Буфер out выделен вызывающей стороной для n записей.
#[no_mangle]
pub unsafe extern "C" fn ap_pack_v3(
	records: Obj,
	keys: Obj,
	opened: Obj,
	out: *mut Input,
	n: usize,
) -> i32 {
	if records.is_null()
		|| keys.is_null()
		|| opened.is_null()
		|| out.is_null()
		|| n > super::layout::MAX_ROWS
		|| PyList_Size(records) != n as isize
		|| PyTuple_Size(keys) != key::COUNT
	{
		return -1;
	}
	for (i, row) in std::slice::from_raw_parts_mut(out, n)
		.iter_mut()
		.enumerate()
	{
		let record = PyList_GetItem(records, i as isize);
		if row[request::NATIVE_PACK] == 0.0 {
			continue;
		}
		if fill(record, keys, opened, row).is_none() || !PyErr_Occurred().is_null() {
			PyErr_Clear();
			row[request::ACTOR_ID] = 0.0;
		}
	}
	0
}
