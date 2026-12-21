//! Измерение сборки упорядоченных ссылок в отдельном потоке.
use crate::capture::Obj;
use crate::Job;
use std::thread;

#[link(name = "libpython3.12", kind = "raw-dylib")]
extern "C" {
	fn PyList_Size(obj: Obj) -> isize;
	fn PyList_GetItem(obj: Obj, index: isize) -> Obj;
	fn PyTuple_Size(obj: Obj) -> isize;
	fn PyTuple_GetItem(obj: Obj, index: isize) -> Obj;
}

/// Проверяет, что элементы каждого списка совпадают по идентичности и порядку.
/// # Safety
/// Под GIL передаётся приватный список пар (точный list, точный tuple).
/// Python удерживает все контейнеры, данные наружу не передаются.
#[no_mangle]
pub unsafe extern "C" fn unchanged(rows: Obj) -> i32 {
	for i in 0..PyList_Size(rows) {
		let row = PyList_GetItem(rows, i);
		let current = PyTuple_GetItem(row, 0);
		let frozen = PyTuple_GetItem(row, 1);
		let len = PyList_Size(current);
		if len != PyTuple_Size(frozen) {
			return 0;
		}
		for j in 0..len {
			if PyList_GetItem(current, j) != PyTuple_GetItem(frozen, j) {
				return 0;
			}
		}
	}
	1
}

struct References<'a> {
	bytes: &'a [u8],
}

impl References<'_> {
	fn take(&mut self, count: usize) -> Option<&[u8]> {
		let (prefix, rest) = self.bytes.split_at_checked(count)?;
		self.bytes = rest;
		Some(prefix)
	}

	// Только повторный dump приватного списка ссылок под протоколом 5.
	// Любая неожиданная команда отменяет эксперимент.
	fn next(&mut self) -> Option<u32> {
		loop {
			match self.take(1)?[0] {
				0x80 => {
					if self.take(1)? != [5] {
						return None;
					}
				}
				0x95 => {
					self.take(8)?;
				}
				b']' | 0x94 | b'(' | b'a' | b'e' => (),
				b'h' => return Some(u32::from(self.take(1)?[0])),
				b'j' => return Some(u32::from_le_bytes(self.take(4)?.try_into().ok()?)),
				_ => return None,
			}
		}
	}
}

fn merge(mut plan: Vec<u8>, bytes: &[u8]) -> Option<Vec<u8>> {
	let mut refs = References { bytes };
	let mut pos = 0;
	while pos < plan.len() {
		match plan[pos] {
			b'j' => pos += 5,
			b'(' | b'e' | b'0' => pos += 1,
			0 => {
				let slot = plan.get_mut(pos..pos + 5)?;
				slot[0] = b'j';
				slot[1..].copy_from_slice(&refs.next()?.to_le_bytes());
				pos += 5;
			}
			_ => return None,
		}
	}
	if pos != plan.len() || !matches!(refs.bytes, b"e." | b"a." | b".") {
		return None;
	}
	Some(plan)
}

/// Запускает сборку из двух независимых копий. NULL означает отказ запуска.
/// # Safety
/// Входы указывают на непрерывные массивы байтов указанных размеров, живые
/// до возврата из функции. Рабочий поток не хранит указателей и не требует GIL.
/// Результат передаётся finish ровно один раз.
#[no_mangle]
pub unsafe extern "C" fn start_merge(
	plan: *const u8,
	size: usize,
	refs: *const u8,
	len: usize,
) -> *mut Job {
	if plan.is_null() || refs.is_null() || size == 0 || len == 0 {
		return std::ptr::null_mut();
	}
	let plan = std::slice::from_raw_parts(plan, size).to_vec();
	let refs = std::slice::from_raw_parts(refs, len).to_vec();
	match thread::Builder::new().spawn(move || merge(plan, &refs).unwrap_or_default()) {
		Ok(job) => Box::into_raw(Box::new(job)),
		Err(_) => std::ptr::null_mut(),
	}
}
