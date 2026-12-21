//! Точки входа ctypes. Все указатели действительны только во время вызова.

mod flags;
mod history;
pub(crate) mod layout;
mod pack;
mod python;
mod watch;

pub(crate) mod input;
pub(crate) mod output;

use crate::runtime::{batch, pool};

pub type Input = [f64; layout::request::WIDTH];
pub type Output = [f64; layout::response::WIDTH];

/// Создаёт пул один раз и возвращает фактическое число потоков.
#[no_mangle]
pub extern "C" fn ap_init(threads: usize) -> usize {
	pool::initialize(threads)
}

/// Возвращает 0 при успехе, -1 без пула, -2 при неверных аргументах, -3 при панике.
///
/// # Safety
/// Вызывающий код предоставляет два непересекающихся выровненных массива по
/// `n` строк. До возврата функции вход неизменяем, выход доступен только Rust.
#[no_mangle]
pub unsafe extern "C" fn ap_batch_v1(
	input: *const Input,
	output: *mut Output,
	n: usize,
	now: i64,
) -> i32 {
	let Some(pool) = pool::current() else {
		return -1;
	};

	if input.is_null()
		|| output.is_null()
		|| n > layout::MAX_ROWS
		|| !(0..=10_000_000_000).contains(&now)
	{
		return -2;
	}

	// Размеры строк закреплены в layout.rs. Rayon завершит работу до возврата в Python.
	let inputs = unsafe { std::slice::from_raw_parts(input, n) };
	let outputs = unsafe { std::slice::from_raw_parts_mut(output, n) };

	std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
		pool.install(|| batch::process(inputs, outputs, now))
	}))
	.map_or(-3, |_| 0)
}

/// Версия протокола DLL и Python.
#[no_mangle]
pub extern "C" fn ap_layout() -> i32 {
	layout::ABI_VERSION
}
