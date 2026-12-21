//! Весь доступ к объектам выполняется синхронно под GIL CPython 3.12.
use crate::encode::{Atom, Snapshot};
use std::collections::HashMap;
use std::ffi::c_void;

pub type Obj = *mut c_void;
#[link(name = "libpython3.12", kind = "raw-dylib")]
extern "C" {
	fn PyObject_Type(obj: Obj) -> Obj;
	fn Py_DecRef(obj: Obj);
	fn PyList_Size(obj: Obj) -> isize;
	fn PyList_GetItem(obj: Obj, index: isize) -> Obj;
	fn PyTuple_Size(obj: Obj) -> isize;
	fn PyTuple_GetItem(obj: Obj, index: isize) -> Obj;
	fn PyLong_AsLongLongAndOverflow(obj: Obj, overflow: *mut i32) -> i64;
	fn PyFloat_AsDouble(obj: Obj) -> f64;
	fn PyUnicode_AsUTF8AndSize(obj: Obj, len: *mut isize) -> *const u8;
}

#[repr(C)]
pub struct Types {
	list: Obj,
	tuple: Obj,
	text: Obj,
	int: Obj,
	float: Obj,
	null: Obj,
	yes: Obj,
	no: Obj,
}

// Все объекты удерживаются исходным списком на протяжении захвата.
// Адреса используются только для различения объектов внутри этого вызова.
#[derive(Default)]
struct Pool {
	ids: HashMap<usize, u32>,
	strings: Vec<Vec<u8>>,
}

/// # Safety
/// Вызывающий удерживает GIL и живую ссылку на obj. Новую ссылку на тип
/// отпускаем сразу, сам объект продолжает удерживать свой тип.
unsafe fn kind(obj: Obj) -> Obj {
	let result = PyObject_Type(obj);
	Py_DecRef(result);
	result
}

impl Pool {
	fn index(&mut self, obj: Obj) -> Option<u32> {
		let next = u32::try_from(self.ids.len()).ok()?;
		Some(*self.ids.entry(obj as usize).or_insert(next))
	}

	/// # Safety
	/// obj и таблица типов заимствованы под GIL. Указатель UTF-8 принадлежит
	/// строке Python и используется только для немедленного копирования.
	unsafe fn atom(&mut self, obj: Obj, types: &Types) -> Option<Atom> {
		if obj == types.null {
			return Some(Atom::Null);
		}
		if obj == types.yes || obj == types.no {
			return Some(Atom::Bool(obj == types.yes));
		}

		let class = kind(obj);
		if class == types.int {
			let mut overflow = 0;
			let number = PyLong_AsLongLongAndOverflow(obj, &mut overflow);
			return (overflow == 0).then_some(Atom::Int(number));
		}
		if class == types.float {
			return Some(Atom::Float(PyFloat_AsDouble(obj)));
		}
		if class != types.text {
			return None;
		}

		let id = self.index(obj)?;
		if id as usize == self.strings.len() {
			let mut len = 0;
			let bytes = PyUnicode_AsUTF8AndSize(obj, &mut len);
			if bytes.is_null() || u32::try_from(len).is_err() {
				return None;
			}
			self
				.strings
				.push(std::slice::from_raw_parts(bytes, len as usize).to_vec());
		}
		Some(Atom::Text(id))
	}
}

/// # Safety
/// Живой список и подлинные встроенные типы передаёт тест под GIL.
/// Элементы заимствованы, результат владеет всеми данными независимо от Python.
pub unsafe fn freeze(list: Obj, types: &Types) -> Option<Snapshot> {
	if kind(list) != types.list {
		return None;
	}
	let count = PyList_Size(list);
	let mut rows = Vec::with_capacity(count as usize);
	let mut strings = Pool::default();
	let mut pairs = Pool::default();
	pairs.ids.reserve(count as usize);
	for index in 0..count {
		let pair = PyList_GetItem(list, index);
		if kind(pair) != types.tuple || PyTuple_Size(pair) != 2 {
			return None;
		}
		let left = strings.atom(PyTuple_GetItem(pair, 0), types)?;
		let right = strings.atom(PyTuple_GetItem(pair, 1), types)?;
		rows.push((pairs.index(pair)?, left, right));
	}
	Some(Snapshot {
		strings: strings.strings,
		rows,
	})
}
