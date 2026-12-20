//! Проверка уже установленных подписок без создания новых weakref и итераторов.
use super::python::*;
use std::ptr::null_mut;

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
	/// value заимствовано у живого словаря. PyObject_Type возвращает новую ссылку.
	unsafe fn matches(&self, value: Obj, first: isize, last: isize) -> bool {
		if value.is_null() {
			return false;
		}
		let class = PyObject_Type(value);
		if class.is_null() {
			return false;
		}
		let ok = (first..=last).any(|i| class == self.key(i));
		Py_DecRef(class);
		ok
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
			&& (field != 2 || PySet_Contains(self.birthdays, id) == 1);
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
			&& (fields == self.key(4)
				|| (field == 3 && PyObject_RichCompareBool(fields, self.key(5), 2) == 1))
	}

	/// # Safety
	/// Проверяем только точные типы, которыми управляет Ren’Py. В рабочей
	/// анкете встречаются списки локаций и реплик. Во время PyDict_Next
	/// нет изменения словаря. Любая иная вложенность остаётся в Python.
	unsafe fn flat_dict(&self, dict: Obj, allow_lists: bool) -> bool {
		if !self.matches(dict, 6, 6) || !self.watched(dict, 1) {
			return false;
		}
		let mut pos = 0;
		let mut item = null_mut();
		while PyDict_Next(dict, &mut pos, null_mut(), &mut item) != 0 {
			if !(self.matches(item, 8, 13) || allow_lists && self.flat_list(item, 1)) {
				return false;
			}
		}
		true
	}

	/// # Safety
	/// Список заимствован из живого словаря под GIL. Индексы ограничены PyList_Size.
	unsafe fn flat_list(&self, list: Obj, field: isize) -> bool {
		self.matches(list, 7, 7)
			&& self.watched(list, field)
			&& (0..PyList_Size(list)).all(|i| self.matches(PyList_GetItem(list, i), 8, 13))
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
		|| PyTuple_Size(keys) != 14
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
	let work = get(0);
	let stats = get(1);
	let birthday = get(2);
	let ok =
		(work.is_null() || registry.matches(work, 8, 13) || registry.flat_dict(work, true))
			&& registry.flat_dict(stats, false)
			&& registry.flat_list(birthday, 2)
			&& registry.watched(get(3), 3);
	if !PyErr_Occurred().is_null() {
		PyErr_Clear();
		return 0;
	}
	i32::from(ok)
}
