//! Отдельная исследовательская DLL. Не входит в установку мода.
mod capture;
mod encode;
mod merge;

use capture::{Obj, Types};
use std::thread::{self, JoinHandle};

type Job = JoinHandle<Vec<u8>>;

#[link(name = "libpython3.12", kind = "raw-dylib")]
extern "C" {
	fn PyBytes_FromStringAndSize(data: *const u8, size: isize) -> Obj;
}

/// Возвращает задание или NULL при неподдерживаемом входе.
/// # Safety
/// Только PyDLL под GIL. Список и таблица точных типов живы до возврата.
/// Полученный дескриптор нужно передать finish ровно один раз.
#[no_mangle]
pub unsafe extern "C" fn start(list: Obj, types: &Types) -> *mut Job {
	let Some(snapshot) = capture::freeze(list, types) else {
		return std::ptr::null_mut();
	};
	match thread::Builder::new().spawn(move || encode::serialize(snapshot)) {
		Ok(job) => Box::into_raw(Box::new(job)),
		Err(_) => std::ptr::null_mut(),
	}
}

/// Возвращает новую ссылку на bytes или NULL при ошибке CPython.
/// # Safety
/// Только PyDLL под GIL, job получен из start и ещё не использован.
/// Буфер Rust жив до окончания копирования. Пустой результат означает сбой потока.
#[no_mangle]
pub unsafe extern "C" fn finish(job: *mut Job) -> Obj {
	let data = Box::from_raw(job).join().unwrap_or_default();
	PyBytes_FromStringAndSize(data.as_ptr(), data.len() as isize)
}
