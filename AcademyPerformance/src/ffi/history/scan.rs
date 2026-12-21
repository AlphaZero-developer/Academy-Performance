//! Пакетный обход до первой анкеты, страницы или объекта с пользовательским кодом.
use super::{class, Containers, Owned};
use crate::ffi::python::*;
use std::ptr::null_mut;

impl Containers {
	/// # Safety
	/// Под GIL словарь удерживается стеком. Нестандартные ключи могут
	/// вызвать __eq__, поэтому возвращаем их Python до поиска id_npc.
	unsafe fn scalar_keys(&self, value: Obj) -> bool {
		let mut pos = 0;
		let mut key = null_mut();
		while PyDict_Next(value, &mut pos, &mut key, null_mut()) != 0 {
			if !self.leaves.scalars.contains(&class(key)) {
				return false;
			}
		}
		true
	}
}

/// Убирает обработанную часть стека. Возвращает 1 при обнаружении обычного
/// списка или словаря, 0 в остальных случаях и -1 при исключении CPython.
/// Неподдерживаемый объект остаётся на вершине для обработки в Python.
///
/// # Safety
/// Только PyDLL под GIL, все аргументы заимствованы и живы до конца вызова.
/// pending и seen являются частными list и set, недоступными из графа.
/// pages содержит целочисленные адреса, поле record_key является строкой.
/// Типы и методы списков и словарей проверены на стороне Python.
#[no_mangle]
pub unsafe extern "C" fn ap_history_scan(
	pending: Obj,
	seen: Obj,
	pages: Obj,
	types: Obj,
	record_key: Obj,
) -> i32 {
	if PyTuple_Size(types) != 12 {
		return 0;
	}
	let kinds = Containers::read(types);
	let mut audit = 0;

	loop {
		let size = PyList_Size(pending);
		if size <= 0 {
			return audit;
		}
		let value = PyList_GetItem(pending, size - 1);
		if kinds.leaves.terminal(value) {
			if PyList_SetSlice(pending, size - 1, size, null_mut()) < 0 {
				return -1;
			}
			continue;
		}

		let address = PyLong_FromVoidPtr(value);
		if address.is_null() {
			return -1;
		}
		let identity = Owned(address);
		let known = PySet_Contains(seen, identity.0);
		if known < 0 {
			return -1;
		}
		let kind = class(value);
		let mapping = kind == kinds.dict || kind == kinds.mapping;
		let tuple = kind == kinds.leaves.pair_type;
		if known == 0 {
			if kind == kinds.mapping {
				match PyDict_Contains(pages, identity.0) {
					0 => (),
					1 => return audit,
					_ => return -1,
				}
			}
			if mapping {
				if !kinds.scalar_keys(value) {
					return audit;
				}
				match PyDict_Contains(value, record_key) {
					0 => (),
					1 => return audit,
					_ => return -1,
				}
			} else if !tuple && kind != kinds.list && kind != kinds.sequence {
				return audit;
			}
			if PySet_Add(seen, identity.0) < 0 {
				return -1;
			}
		}

		// Последняя ссылка на контейнер может находиться в самом стеке.
		Py_IncRef(value);
		let _owner = Owned(value);
		if PyList_SetSlice(pending, size - 1, size, null_mut()) < 0 {
			return -1;
		}
		if known != 0 {
			continue;
		}

		if kind == kinds.dict || kind == kinds.list {
			audit = 1;
		}
		let status = if mapping {
			kinds.leaves.values(value, pending)
		} else {
			kinds.leaves.sequence(value, pending, tuple)
		};
		if status < 0 {
			return -1;
		}
	}
}
