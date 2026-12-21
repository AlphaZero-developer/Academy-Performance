//! Частный обход при очистке rollback. Незнакомую ветку целиком обрабатывает Python.
use super::{class, Containers, Owned};
use crate::ffi::python::*;
use std::ptr::null_mut;

// Не обходим глубоко вложенные или очень широкие графы одним вызовом под GIL.
const MAX_DEPTH: usize = 48;
const MAX_NODES: usize = 32_768;

struct Walk {
	kinds: Containers,
	reachable: Obj,
	pages: Obj,
	added: Vec<Owned>,
	pending: Vec<(Owned, usize)>,
}

impl Walk {
	/// # Safety
	/// При обходе под GIL исходный контейнер удерживает child.
	/// Стек получает отдельную ссылку до обработки или отмены ветки.
	unsafe fn push(&mut self, child: Obj, depth: usize) -> bool {
		if self.kinds.leaves.terminal(child) {
			return true;
		}
		if self.pending.len() + self.added.len() >= MAX_NODES {
			return false;
		}
		Py_IncRef(child);
		self.pending.push((Owned(child), depth));
		true
	}

	/// # Safety
	/// Под GIL читаем словарь без страницы. Ключи со ссылками требуют отдельного
	/// прохода перед значениями, который оставляем штатному обходчику.
	unsafe fn mapping(&mut self, value: Obj, depth: usize) -> bool {
		let mut position = 0;
		let mut key = null_mut();
		let mut item = null_mut();
		while PyDict_Next(value, &mut position, &mut key, &mut item) != 0 {
			if !self.kinds.leaves.scalars.contains(&class(key)) || !self.push(item, depth) {
				return false;
			}
		}
		true
	}

	/// # Safety
	/// Только проверенные типы Ren'Py со штатным __dict__. Временная ссылка
	/// на атрибуты освобождается под GIL до обхода дочерних контейнеров.
	unsafe fn plain(&self, value: Obj, identity: Obj, kind: Obj) -> bool {
		if kind != self.kinds.mapping && kind != self.kinds.sequence {
			return true;
		}
		if kind == self.kinds.mapping && PyDict_Contains(self.pages, identity) != 0 {
			return false;
		}
		let fields = PyObject_GenericGetDict(value, null_mut());
		if fields.is_null() {
			return false;
		}
		let attributes = Owned(fields);
		PyDict_Size(attributes.0) == 0
	}

	/// # Safety
	/// value удерживается под GIL. Для списка и словаря проверены методы
	/// итерации. Между чтением длины и элементов нет вызовов Python.
	unsafe fn expand(&mut self, value: Obj, kind: Obj, depth: usize) -> bool {
		let start = self.pending.len();
		if kind == self.kinds.mapping || kind == self.kinds.dict {
			if !self.mapping(value, depth + 1) {
				return false;
			}
		} else if kind == self.kinds.list || kind == self.kinds.sequence {
			for i in 0..PyList_Size(value) {
				if !self.push(PyList_GetItem(value, i), depth + 1) {
					return false;
				}
			}
		} else if kind == self.kinds.leaves.pair_type {
			for i in 0..PyTuple_Size(value) {
				if !self.push(PyTuple_GetItem(value, i), depth + 1) {
					return false;
				}
			}
		} else {
			return false;
		}
		// В отличие от поиска анкет, reached посещает детей слева направо.
		self.pending[start..].reverse();
		true
	}

	/// # Safety
	/// Корень уже зарегистрирован вызывающим. Словарь reachable приватный
	/// и содержит только числовые адреса. Все ссылки остаются под GIL.
	unsafe fn collect(&mut self, root: Obj) -> bool {
		if !self.expand(root, class(root), 0) {
			return false;
		}
		while let Some((value, depth)) = self.pending.pop() {
			if depth > MAX_DEPTH {
				return false;
			}
			let address = PyLong_FromVoidPtr(value.0);
			if address.is_null() {
				return false;
			}
			let identity = Owned(address);
			match PyDict_Contains(self.reachable, identity.0) {
				1 => continue,
				0 => (),
				_ => return false,
			}
			let kind = class(value.0);
			if !self.plain(value.0, identity.0, kind) || !self.expand(value.0, kind, depth) {
				return false;
			}
			if PyDict_SetItem(self.reachable, identity.0, value.0) != 0 {
				return false;
			}
			self.added.push(identity);
		}
		true
	}
}

/// Возвращает 1 после полного обхода, 0 для обработки в Python и -1 при
/// исключении CPython. При отказе удаляются только добавленные этим вызовом ключи.
///
/// # Safety
/// Вызывается через PyDLL под GIL. Аргументы заимствованы на время вызова.
/// root уже проверен и добавлен в reachable. reachable и pages являются разными
/// словарями с целочисленными ключами, types содержит 12 проверенных типов.
/// Вызывающий исключает нестандартные методы, страницы корня и цели-скаляры.
#[no_mangle]
pub unsafe extern "C" fn ap_history_reach(
	root: Obj,
	reachable: Obj,
	pages: Obj,
	types: Obj,
) -> i32 {
	if PyTuple_Size(types) != 12 || reachable == pages {
		return 0;
	}
	let mut walk = Walk {
		kinds: Containers::read(types),
		reachable,
		pages,
		added: Vec::new(),
		pending: Vec::new(),
	};
	if walk.collect(root) {
		return 1;
	}
	for identity in walk.added.iter().rev() {
		PyDict_DelItem(reachable, identity.0);
	}
	if PyErr_Occurred().is_null() {
		0
	} else {
		-1
	}
}
