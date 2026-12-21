//! Отбор потомков при обходе истории. Объекты Python не покидают поток игры.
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

/// # Safety
/// Под GIL объект удерживается исходным контейнером. Сам объект удерживает
/// свой тип, поэтому дополнительную ссылку от PyObject_Type отпускаем сразу.
unsafe fn class(value: Obj) -> Obj {
	let kind = PyObject_Type(value);
	Py_DecRef(kind);
	kind
}

impl Leaves {
	/// # Safety
	/// Под GIL читаем точный tuple либо список со штатной итерацией.
	/// source и отдельный рабочий список удерживаются вызывающей стороной.
	unsafe fn sequence(&self, source: Obj, pending: Obj, tuple: bool) -> i32 {
		let len = if tuple {
			PyTuple_Size(source)
		} else {
			PyList_Size(source)
		};
		for index in 0..len {
			let child = if tuple {
				PyTuple_GetItem(source, index)
			} else {
				PyList_GetItem(source, index)
			};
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
		PyTuple_Size(value) == 2
			&& self.scalars.contains(&class(PyTuple_GetItem(value, 0)))
			&& self.scalars.contains(&class(PyTuple_GetItem(value, 1)))
	}

	/// # Safety
	/// pending является отдельным списком под GIL. При добавлении Python
	/// самостоятельно удерживает элемент. Ошибку передаём вызывающей PyDLL.
	unsafe fn push(&self, pending: Obj, value: Obj) -> bool {
		self.terminal(value) || PyList_Append(pending, value) == 0
	}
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
