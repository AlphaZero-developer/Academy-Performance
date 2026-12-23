//! Пакетный обход до первой анкеты, страницы или объекта с пользовательским кодом.
use super::{class, elements, Containers, Owned};
use crate::ffi::python::*;
use std::ptr::null_mut;

impl Containers {
	/// # Safety
	/// Под GIL словарь удерживается стеком. Нестандартные ключи могут
	/// вызвать __eq__, поэтому возвращаем их Python до поиска id_npc.
	unsafe fn children(&self, value: Obj, children: &mut Vec<Obj>) -> bool {
		let mut pos = 0;
		let mut key = null_mut();
		let mut item = null_mut();
		children.clear();
		while PyDict_Next(value, &mut pos, &mut key, &mut item) != 0 {
			if !self.leaves.scalars.contains(&class(key)) {
				return false;
			}
			if let Some(child) = self.leaves.child(item) {
				children.push(child);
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
	// Корни остаются в pending до возврата в Python. Под GIL потомки
	// принадлежат этим корням, а стек хранит только заимствованные ссылки.
	let size = PyList_Size(pending);
	let mut remaining = size;
	let mut stack = Vec::new();
	let mut children = Vec::new();

	loop {
		let value = if let Some(item) = stack.pop() {
			item
		} else if remaining > 0 {
			remaining -= 1;
			PyList_GetItem(pending, remaining)
		} else {
			break;
		};
		if kinds.leaves.terminal(value) {
			continue;
		}

		let address = PyLong_FromVoidPtr(value);
		if address.is_null() {
			return -1;
		}
		let identity = Owned(address);
		match PySet_Contains(seen, identity.0) {
			1 => continue,
			0 => (),
			_ => return -1,
		}

		let kind = class(value);
		let tuple = kind == kinds.leaves.pair_type;
		if kind == kinds.dict || kind == kinds.mapping {
			if kind == kinds.mapping {
				match PyDict_Contains(pages, identity.0) {
					0 => (),
					1 => {
						stack.push(value);
						break;
					}
					_ => return -1,
				}
			}
			if !kinds.children(value, &mut children) || PyDict_Contains(value, record_key) != 0 {
				if !PyErr_Occurred().is_null() {
					return -1;
				}
				stack.push(value);
				break;
			}
			stack.append(&mut children);
		} else if tuple || kind == kinds.list || kind == kinds.sequence {
			let (items, count) = elements(value, tuple);
			for index in 0..count {
				if let Some(child) = kinds.leaves.child(*items.offset(index)) {
					stack.push(child);
				}
			}
		} else {
			stack.push(value);
			break;
		}
		if PySet_Add(seen, identity.0) < 0 {
			return -1;
		}
		if kind == kinds.dict || kind == kinds.list {
			audit = 1;
		}
	}

	// Сначала передаём оставшиеся ссылки списку. Удаление прежних
	// корней может освободить последнего владельца вложенной ветки.
	for child in stack {
		if PyList_Append(pending, child) < 0 {
			return -1;
		}
	}
	if PyList_SetSlice(pending, remaining, size, null_mut()) < 0 {
		return -1;
	}
	audit
}
