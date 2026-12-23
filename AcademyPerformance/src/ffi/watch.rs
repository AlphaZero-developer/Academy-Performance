//! Проверка уже установленных подписок без создания новых weakref и итераторов.
use super::python::*;
use std::ptr::null_mut;

// Порядок значений передаёт hooks/watch.py. Диапазон скалярных типов непрерывен.
const WORK: isize = 0;
const STATS: isize = 1;
const BIRTHDAY: isize = 2;
const APPEARANCE: isize = 3;
const ALL_FIELDS: isize = 4;
const APPEARANCE_FIELDS: isize = 5;
const DICT: isize = 6;
const LIST: isize = 7;
const FIRST_SCALAR: isize = 8;
const LAST_SCALAR: isize = 13;
// График работы, набор смен и описание смены. Списки реплик идут ниже.
const WORK_LEVELS: usize = 3;

struct Registry {
	keys: Obj,
	watches: Obj,
	actor: Obj,
	pages: Obj,
	birthdays: Obj,
}

impl Registry {
	/// # Safety
	/// Кортеж из 14 элементов проверен в ap_watched. Все ссылки удерживаются под GIL.
	unsafe fn key(&self, i: isize) -> Obj {
		PyTuple_GetItem(self.keys, i)
	}

	/// # Safety
	/// Список или словарь удерживает value под GIL до конца сравнения типов.
	unsafe fn matches(&self, value: Obj, first: isize, last: isize) -> bool {
		if value.is_null() {
			return false;
		}
		let kind = class(value);
		(first..=last).any(|i| kind == self.key(i))
	}

	/// # Safety
	/// Реестр принадлежит academy_distribution_runtime. Ключ id создаётся и
	/// освобождается здесь. Остальные ссылки заимствованы при удержании GIL.
	unsafe fn watched(&self, value: Obj, field: isize) -> bool {
		if value.is_null() {
			return false;
		}
		let id = PyLong_FromVoidPtr(value);
		if id.is_null() {
			return false;
		}
		let entry = PyDict_GetItem(self.watches, id);
		let live = !entry.is_null()
			&& PyDict_GetItem(self.pages, id).is_null()
			&& (field != BIRTHDAY || PySet_Contains(self.birthdays, id) == 1);
		Py_DecRef(id);
		if !live || PyTuple_Size(entry) != 3 {
			return false;
		}
		let reference = PyTuple_GetItem(entry, 0);
		let actors = PyTuple_GetItem(entry, 1);
		let fields = PyTuple_GetItem(entry, 2);
		// Py_EQ = 2. Сравнение требуется только для маски внешности.
		PyWeakref_GetObject(reference) == value
			&& PySet_Contains(actors, self.actor) == 1
			&& (fields == self.key(ALL_FIELDS)
				|| (field == APPEARANCE
					&& PyObject_RichCompareBool(fields, self.key(APPEARANCE_FIELDS), PY_EQ) == 1))
	}

	/// # Safety
	/// Проверяем только точные типы, которыми управляет Ren’Py. В рабочей
	/// анкете встречаются списки локаций и реплик. Под GIL родитель удерживает
	/// потомков до завершения PyDict_Next. На каждом уровне проверяем подписку
	/// и отсутствие страницы. Ограничение глубины исключает повторный обход цикла.
	unsafe fn checked_dict(&self, dict: Obj, levels: usize) -> bool {
		if !self.matches(dict, DICT, DICT) || !self.watched(dict, STATS) {
			return false;
		}
		let mut pos = 0;
		let mut item = null_mut();
		while PyDict_Next(dict, &mut pos, null_mut(), &mut item) != 0 {
			if self.matches(item, FIRST_SCALAR, LAST_SCALAR) {
				continue;
			}
			if levels == 0 {
				return false;
			}
			if self.flat_list(item, STATS) {
				continue;
			}
			if levels == 1 || !self.checked_dict(item, levels - 1) {
				return false;
			}
		}
		true
	}

	/// # Safety
	/// Список заимствован из живого словаря под GIL. Индексы ограничены PyList_Size.
	unsafe fn flat_list(&self, list: Obj, field: isize) -> bool {
		self.matches(list, LIST, LIST)
			&& self.watched(list, field)
			&& (0..PyList_Size(list))
				.all(|i| self.matches(PyList_GetItem(list, i), FIRST_SCALAR, LAST_SCALAR))
	}
}

/// Возвращает 1 только для неизменённой подписки на типовую анкету.
/// Проверка корневого объекта и его маски выполняется вызывающим кодом.
///
/// # Safety
/// PyDLL держит GIL. npc — резидентный словарь. keys содержит имена полей,
/// None, маску внешности и точные типы. Реестры и actor живут до возврата.
#[no_mangle]
pub unsafe extern "C" fn ap_watched(
	npc: Obj,
	actor: Obj,
	keys: Obj,
	watches: Obj,
	pages: Obj,
	birthdays: Obj,
) -> i32 {
	if [npc, actor, keys, watches, pages, birthdays]
		.iter()
		.any(|o| o.is_null())
		|| PyTuple_Size(keys) != LAST_SCALAR + 1
	{
		return 0;
	}
	let registry = Registry {
		keys,
		watches,
		actor,
		pages,
		birthdays,
	};
	let get = |i| PyDict_GetItem(npc, registry.key(i));
	let work = get(WORK);
	let stats = get(STATS);
	let birthday = get(BIRTHDAY);
	let ok = (work.is_null()
		|| registry.matches(work, FIRST_SCALAR, LAST_SCALAR)
		|| registry.checked_dict(work, WORK_LEVELS))
		&& registry.checked_dict(stats, 0)
		&& registry.flat_list(birthday, BIRTHDAY)
		&& registry.watched(get(APPEARANCE), APPEARANCE);
	if !PyErr_Occurred().is_null() {
		PyErr_Clear();
		return 0;
	}
	i32::from(ok)
}
