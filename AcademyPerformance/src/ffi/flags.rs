//! Заполнение признаков из резидентной анкеты. Поля работы нормализует сама игра.
use super::{python::*, Input};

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
	let key = |i| PyTuple_GetItem(keys, i);
	let field = |obj, i| PyDict_GetItem(obj, key(i));
	let eq = |obj: Obj, i| !obj.is_null() && PyObject_RichCompareBool(obj, key(i), 2) == 1;
	let yes = |i| truth(field(npc, i));
	let chrono = field(profile, 25);
	row[30] = if eq(chrono, 26) || eq(chrono, 27) {
		1.0
	} else if eq(chrono, 28) {
		2.0
	} else {
		0.0
	};
	row[16] = u8::from(eq(field(npc, 29), 30)) as f64;
	row[17] = u8::from(!yes(31) && !yes(32)) as f64;
	row[29] = u8::from(yes(33) || yes(34) || row[29] != 0.0) as f64;
	row[34] =
		u8::from(eq(field(profile, 35), 36) && PySet_Contains(opened, key(36)) == 1) as f64;
	row[41] = u8::from(PySet_Contains(opened, key(37)) == 1) as f64;
	// У неработающего NPC обнуляем след предыдущей строки из повторного буфера.
	row[18] = -1.0;
	row[19] = 0.0;
	row[20] = 0.0;
	row[21] = 0.0;
	row[35] = 0.0;
	let work = field(profile, 38);
	if truth(work) {
		let start = num(field(work, 39))?;
		let end = num(field(work, 40))?;
		let duration = if end > start {
			end - start
		} else {
			1440.0 + end - start
		};
		let places = field(work, 43);
		if duration <= 0.0 || duration > 1440.0 || places.is_null() {
			return None;
		}
		row[18] = start;
		row[19] = duration;
		row[20] = u8::from(truth(field(work, 41))) as f64;
		if duration >= 360.0 {
			row[21] = num(field(work, 42)).unwrap_or(30.0);
		}
		row[35] = PyTuple_Size(places) as f64;
	}
	Some(())
}
