//! Отбор потомков при обходе истории. Объекты Python не покидают поток игры.
mod freeze;
mod reachable;
mod scan;

use super::python::*;
use std::ptr::null_mut;

// Не экспортируем ссылки в Python и не передаём их в Rayon.
struct Owned(Obj);

impl Drop for Owned {
	fn drop(&mut self) {
		// SAFETY: создаётся только для ненулевой новой ссылки в границах вызова PyDLL.
		unsafe { Py_DecRef(self.0) };
	}
}

struct Containers {
	list: Obj,
	dict: Obj,
	mapping: Obj,
	sequence: Obj,
	leaves: Leaves,
}

impl Containers {
	/// # Safety
	/// Владелец передал кортеж из 12 типов в порядке hooks/containers.py.
	/// Python удерживает их под GIL до возврата из функции DLL.
	unsafe fn read(types: Obj) -> Self {
		Self {
			list: PyTuple_GetItem(types, 0),
			dict: PyTuple_GetItem(types, 1),
			mapping: PyTuple_GetItem(types, 2),
			sequence: PyTuple_GetItem(types, 11),
			leaves: Leaves {
				pair_type: PyTuple_GetItem(types, 3),
				scalars: std::array::from_fn(|i| PyTuple_GetItem(types, 4 + i as isize)),
			},
		}
	}
}

struct Leaves {
	pair_type: Obj,
	scalars: [Obj; 7],
}

/// Возвращает 2 при совпадении схемы, 1 для новых строковых полей без id_npc,
/// 0 для полного разбора в Python. Ничего не меняет в журнале.
///
/// # Safety
/// PyDLL держит GIL и заимствованные ссылки до возврата. Аргументы
/// являются точным tuple пар, точной строкой и tuple ранее проверенных
/// строковых ключей без record_key. Пары принадлежат кортежу.
/// Сравнение встроенных строк не вызывает обработчики игрового кода.
#[no_mangle]
pub unsafe extern "C" fn ap_history_fields(rows: Obj, record_key: Obj, keys: Obj) -> i32 {
	let pair_type = class(rows);
	let string_type = class(record_key);
	let count = PyTuple_Size(rows);
	let mut matches = count > 0 && PyTuple_Size(keys) == count;
	// Оба массива принадлежат неизменяемым tuple в CPython 3.12 x64.
	// Доступ к keys возможен только при совпадении размеров.
	let rows = rows.cast::<TupleHeader>().add(1).cast::<Obj>();
	let keys = keys.cast::<TupleHeader>().add(1).cast::<Obj>();
	for index in 0..count {
		let pair = *rows.offset(index);
		let Some([key, _]) = pair_items(pair, pair_type) else {
			return 0;
		};
		if matches && key == *keys.offset(index) {
			continue;
		}
		matches = false;
		if class(key) != string_type || PyUnicode_Compare(key, record_key) == 0 {
			return 0;
		}
	}
	if matches {
		2
	} else {
		1
	}
}

// Заголовок PyObject в обычной сборке CPython 3.12 x64 без Py_TRACE_REFS.
// Для миллионов проверок при обходе журнала достаточно заимствованного типа.
#[repr(C)]
struct ObjectHeader {
	refcount: isize,
	kind: Obj,
}

#[repr(C)]
struct TupleHeader {
	object: ObjectHeader,
	size: isize,
}

#[repr(C)]
struct ListHeader {
	header: TupleHeader,
	items: *const Obj,
	allocated: isize,
}

/// # Safety
/// Под GIL source является tuple либо list со стандартным префиксом
/// CPython 3.12 x64. Мост проверяет размеры. До конца чтения владелец
/// удерживает контейнер и не меняет его длину. У пустого списка указатель
/// может быть NULL, поэтому разыменование допустимо только в пределах длины.
#[inline]
unsafe fn elements(source: Obj, tuple: bool) -> (*const Obj, isize) {
	let header = source.cast::<TupleHeader>();
	let items = if tuple {
		header.add(1).cast::<Obj>().cast_const()
	} else {
		(*source.cast::<ListHeader>()).items
	};
	(items, (*header).size)
}

/// # Safety
/// Под GIL value удерживается владельцем, exact является типом tuple.
/// Размер заголовка и шаг массива проверяет мост для CPython 3.12 x64.
/// Только после проверки длины читаем два заимствованных указателя,
/// действительных до освобождения кортежа.
#[inline]
unsafe fn pair_items(value: Obj, exact: Obj) -> Option<[Obj; 2]> {
	let header = value.cast::<TupleHeader>();
	if class(value) != exact || (*header).size != 2 {
		return None;
	}
	Some(header.add(1).cast::<[Obj; 2]>().read())
}

/// # Safety
/// Ненулевой объект CPython 3.12 удерживается исходным контейнером под GIL.
/// Как у Py_TYPE, тип заимствован только до освобождения владельца. Разметку
/// заголовка проверяет мост до подключения функций обхода.
#[inline]
unsafe fn class(value: Obj) -> Obj {
	(*value.cast::<ObjectHeader>()).kind
}

/// Разделяет частные пары журнала на ключи и значения для восстановления
/// через list(zip(...)). Возвращает 1 при успехе, 0 для обычной сериализации,
/// -1 при ошибке CPython. При отказе оба выходных списка отбрасываются.
///
/// # Safety
/// Под GIL rows является точным списком, keys и values отдельными пустыми
/// списками, pair_type и key_type точными типами tuple и str. Все аргументы
/// заимствованы на время вызова PyDLL. PyList_Append удерживает свои ссылки.
/// Пары с другими владельцами требуют сохранения идентичности через memo.
#[no_mangle]
pub unsafe extern "C" fn ap_history_columns(
	rows: Obj,
	keys: Obj,
	values: Obj,
	pair_type: Obj,
	key_type: Obj,
) -> i32 {
	for i in 0..PyList_Size(rows) {
		let pair = PyList_GetItem(rows, i);
		let Some([key, value]) = pair_items(pair, pair_type) else {
			return 0;
		};
		if (*pair.cast::<ObjectHeader>()).refcount != 1 || class(key) != key_type {
			return 0;
		}
		if PyList_Append(keys, key) < 0 || PyList_Append(values, value) < 0 {
			return -1;
		}
	}
	1
}

impl Leaves {
	/// # Safety
	/// Под GIL читаем точный tuple либо список со штатной итерацией.
	/// source и отдельный рабочий список удерживаются вызывающей стороной.
	unsafe fn sequence(&self, source: Obj, pending: Obj, tuple: bool) -> i32 {
		let (items, len) = elements(source, tuple);
		for index in 0..len {
			let child = *items.offset(index);
			if !self.push(pending, child) {
				return -1;
			}
		}
		1
	}

	/// # Safety
	/// Оба контейнера живы под GIL. При обходе не вызываем Python-код,
	/// который мог бы изменить исходный словарь.
	unsafe fn values(&self, source: Obj, pending: Obj) -> i32 {
		let mut pos = 0;
		let mut value = null_mut();
		while PyDict_Next(source, &mut pos, null_mut(), &mut value) != 0 {
			if !self.push(pending, value) {
				return -1;
			}
		}
		1
	}

	/// # Safety
	/// Типы, контейнер и его элементы живы до конца вызова под GIL.
	/// Только точный tuple можно разбирать без пользовательских вызовов.
	unsafe fn terminal(&self, value: Obj) -> bool {
		let kind = class(value);
		if kind != self.pair_type {
			return self.scalars.contains(&kind);
		}
		let Some([key, item]) = pair_items(value, self.pair_type) else {
			return false;
		};
		self.scalars.contains(&class(key)) && self.scalars.contains(&class(item))
	}

	/// # Safety
	/// Значение и возможная пара принадлежат контейнеру под GIL.
	/// Заимствованная ссылка действительна до изменения этого контейнера.
	unsafe fn child(&self, value: Obj) -> Option<Obj> {
		// В журнале ключ пары обычно строка. Единственная возможная
		// ветвь обхода находится в значении. Сам кортеж неизменяем
		// и не участвует в аудите изменяемых контейнеров.
		let next = match pair_items(value, self.pair_type) {
			Some([key, item]) if self.scalars.contains(&class(key)) => item,
			_ => value,
		};
		(!self.scalars.contains(&class(next))).then_some(next)
	}

	/// # Safety
	/// pending является отдельным списком под GIL и удерживает добавленную ссылку.
	unsafe fn push(&self, pending: Obj, value: Obj) -> bool {
		match self.child(value) {
			Some(item) => PyList_Append(pending, item) == 0,
			None => true,
		}
	}
}

/// Возвращает 1 для словаря только с точными строковыми ключами, иначе 0.
///
/// # Safety
/// Под GIL PyDLL удерживает словарь либо его проверенный подкласс и тип str.
/// Ключ заимствован до следующего шага. Пользовательский Python не вызывается.
#[no_mangle]
pub unsafe extern "C" fn ap_history_string_keys(value: Obj, string: Obj) -> i32 {
	let mut pos = 0;
	let mut key = null_mut();
	while PyDict_Next(value, &mut pos, &mut key, null_mut()) != 0 {
		if class(key) != string {
			return 0;
		}
	}
	1
}

/// Добавляет потенциальные ссылки на анкеты в порядке исходного контейнера.
/// Возвращает 1 при успехе, 0 для штатного обхода и -1 при исключении Python.
///
/// # Safety
/// Вызывается через PyDLL под GIL. Все аргументы заимствованы и непусты.
/// types содержит точные встроенные классы и проверенный RevertableDict.
/// Для словарей вызывающий исключает страницы и нестандартные представления.
/// pending является отдельным списком обхода, не доступным из source.
#[no_mangle]
pub unsafe extern "C" fn ap_history_children(source: Obj, pending: Obj, types: Obj) -> i32 {
	if PyTuple_Size(types) != 11 || source == pending {
		return 0;
	}
	let list = PyTuple_GetItem(types, 0);
	let kind = class(source);
	if class(pending) != list {
		return 0;
	}
	let leaves = Leaves {
		pair_type: PyTuple_GetItem(types, 3),
		scalars: std::array::from_fn(|i| PyTuple_GetItem(types, 4 + i as isize)),
	};

	if kind == list {
		leaves.sequence(source, pending, false)
	} else if kind == PyTuple_GetItem(types, 1) || kind == PyTuple_GetItem(types, 2) {
		leaves.values(source, pending)
	} else {
		0
	}
}
