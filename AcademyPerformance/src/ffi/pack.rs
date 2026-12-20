//! Быстрое чтение нормализованных записей CPython 3.12 под GIL.
//! Заимствованные объекты существуют только до возврата в Python.
use super::python::*;
use super::Input;
/// Границы интервалов передаются без округления.
///
/// # Safety
/// logs указывает на список Python, которым владеет состояние до конца пакета под GIL.
unsafe fn history(logs: Obj, row: &mut Input) -> Option<()> {
	let count = PyList_Size(logs);
	if !(0..=12).contains(&count) {
		return None;
	}
	row[42] = count as f64;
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
		let j = 55 + i as usize * 2;
		row[j] = start;
		row[j + 1] = end;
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
	if !(0..=12).contains(&n) {
		return None;
	}
	row[37] = n as f64;
	row[40] = -1.0;
	let mut mask = 0;
	for i in 0..n {
		let place = PyTuple_GetItem(places, i);
		if place.is_null() {
			return None;
		}
		let mut w = num(PyDict_GetItem(weights, place))?.max(0.05);
		if PyUnicode_Compare(place, beach) == 0 {
			row[40] = i as f64;
			if row[33] != 0.0 {
				w = w.max(3.2);
			}
		}
		if PySet_Contains(opened, place) == 1 {
			mask |= 1 << i;
		}
		row[43 + i as usize] = w;
	}
	row[38] = 0.0;
	row[39] = mask as f64;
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
	let field = |d: Obj, k| PyDict_GetItem(d, PyTuple_GetItem(keys, k));
	let logs = field(old, 0);
	let places = field(profile, 1);
	let weights = field(profile, 2);
	if logs.is_null() || places.is_null() || weights.is_null() {
		return None;
	}
	history(logs, row)?;
	leisure(places, weights, opened, PyTuple_GetItem(keys, 3), row)?;
	for (dst, k) in [
		(12, 4),
		(13, 5),
		(14, 6),
		(22, 7),
		(23, 8),
		(24, 9),
		(25, 10),
	] {
		row[dst] = num(field(profile, k))?;
	}
	for (dst, k) in [(1, 11), (4, 12), (5, 13), (6, 14)] {
		row[dst] = num(field(old, k))?;
	}
	row[3] = truth(field(old, 15)) as u8 as f64;
	let observed = field(old, 16);
	if observed.is_null() {
		return None;
	}
	row[8] = truth(field(observed, 17)) as u8 as f64;
	row[9] = truth(field(observed, 18)) as u8 as f64;
	row[10] = num(field(observed, 19))?;
	let att = field(old, 20);
	row[26] = -999999.0;
	if !att.is_null() && truth(att) && num(field(att, 21))? == 2.0 {
		row[26] = num(field(att, 22))?;
		row[27] = truth(field(att, 23)) as u8 as f64;
		row[28] = num(field(att, 24))?;
	}
	Some(())
}
/// Заполняет строки с флагом 79. Неподдерживаемые записи получат нулевой ID.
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
		|| n > 1000000
		|| PyList_Size(records) != n as isize
		|| PyTuple_Size(keys) != 44
	{
		return -1;
	}
	for (i, row) in std::slice::from_raw_parts_mut(out, n)
		.iter_mut()
		.enumerate()
	{
		let record = PyList_GetItem(records, i as isize);
		if row[79] == 0.0 {
			continue;
		}
		if fill(record, keys, opened, row).is_none() || !PyErr_Occurred().is_null() {
			PyErr_Clear();
			row[0] = 0.0;
		}
	}
	0
}
