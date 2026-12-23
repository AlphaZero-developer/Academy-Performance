//! Заимствования CPython 3.12 ограничены вызовом PyDLL с удерживаемым GIL.
use std::ffi::c_void;
pub(super) type Obj = *mut c_void;
pub(super) const PY_EQ: i32 = 2;

// Заголовок PyObject в обычной сборке CPython 3.12 x64 без Py_TRACE_REFS.
#[repr(C)]
pub(super) struct ObjectHeader {
	pub(super) refcount: isize,
	kind: Obj,
}

/// # Safety
/// Ненулевой объект CPython 3.12 удерживается исходным контейнером под GIL.
/// Как у Py_TYPE, тип заимствован только до освобождения владельца. Разметку
/// заголовка проверяет мост до подключения функций обхода.
#[inline]
pub(super) unsafe fn class(value: Obj) -> Obj {
	(*value.cast::<ObjectHeader>()).kind
}

#[link(name = "libpython3.12", kind = "raw-dylib")]
extern "C" {
	pub(super) fn _PyDict_NewPresized(size: isize) -> Obj;
	pub(super) fn PyDict_Copy(d: Obj) -> Obj;
	pub(super) fn PyDict_Items(d: Obj) -> Obj;
	pub(super) fn PyList_GetSlice(list: Obj, start: isize, end: isize) -> Obj;
	pub(super) fn PyList_SetItem(list: Obj, i: isize, value: Obj) -> i32;
	pub(super) fn PyTuple_New(size: isize) -> Obj;
	pub(super) fn PyTuple_SetItem(tuple: Obj, index: isize, item: Obj) -> i32;
	pub(super) fn PyObject_CallOneArg(callable: Obj, arg: Obj) -> Obj;
	pub(super) fn PyObject_SetAttrString(
		obj: Obj,
		key: *const std::ffi::c_char,
		value: Obj,
	) -> i32;
	pub(super) fn Py_DecRef(obj: Obj);
	pub(super) fn Py_IncRef(obj: Obj);
	pub(super) fn PyDict_SetItem(dict: Obj, key: Obj, value: Obj) -> i32;
	pub(super) fn PyDict_DelItem(dict: Obj, key: Obj) -> i32;
	pub(super) fn PyDict_Size(dict: Obj) -> isize;
	pub(super) fn PyObject_GenericGetDict(obj: Obj, unused: Obj) -> Obj;
	pub(super) fn PyDict_Contains(dict: Obj, key: Obj) -> i32;
	pub(super) fn PySet_Add(set: Obj, key: Obj) -> i32;
	pub(super) fn PyList_SetSlice(list: Obj, start: isize, end: isize, value: Obj) -> i32;
	pub(super) fn PyLong_FromVoidPtr(ptr: Obj) -> Obj;
	pub(super) fn PyDict_Next(
		dict: Obj,
		pos: *mut isize,
		key: *mut Obj,
		value: *mut Obj,
	) -> i32;
	pub(super) fn PyWeakref_GetObject(obj: Obj) -> Obj;
	pub(super) fn PyObject_RichCompareBool(a: Obj, b: Obj, op: i32) -> i32;
	pub(super) fn PyUnicode_Compare(a: Obj, b: Obj) -> i32;
	pub(super) fn PyDict_GetItem(d: Obj, k: Obj) -> Obj;
	pub(super) fn PyList_GetItem(seq: Obj, i: isize) -> Obj;
	pub(super) fn PyList_Append(seq: Obj, value: Obj) -> i32;
	pub(super) fn PyList_Size(seq: Obj) -> isize;
	pub(super) fn PyTuple_GetItem(seq: Obj, i: isize) -> Obj;
	pub(super) fn PyTuple_Size(seq: Obj) -> isize;
	pub(super) fn PyFloat_AsDouble(o: Obj) -> f64;
	pub(super) fn PyObject_IsTrue(o: Obj) -> i32;
	pub(super) fn PySet_Contains(set: Obj, key: Obj) -> i32;
	pub(super) fn PyErr_Occurred() -> Obj;
	pub(super) fn PyErr_Clear();
}
/// # Safety
/// Под GIL передаётся живой объект Python либо NULL для отсутствующего поля.
pub(super) unsafe fn truth(o: Obj) -> bool {
	!o.is_null() && PyObject_IsTrue(o) > 0
}
/// # Safety
/// Объект заимствован до конца вызова под GIL. Ошибку преобразования проверяет пакет.
pub(super) unsafe fn num(o: Obj) -> Option<f64> {
	if o.is_null() {
		return None;
	}
	let d = PyFloat_AsDouble(o);
	d.is_finite().then_some(d)
}
