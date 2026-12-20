use rayon::{ThreadPool, ThreadPoolBuilder};
use std::sync::OnceLock;

const MAX_THREADS: usize = 12;
static POOL: OnceLock<ThreadPool> = OnceLock::new();

pub(crate) fn current() -> Option<&'static ThreadPool> {
	POOL.get()
}

/// Первый успешный запуск определяет размер пула до выхода из игры.
pub(crate) fn initialize(threads: usize) -> usize {
	if !(1..=MAX_THREADS).contains(&threads) {
		return 0;
	}

	if current().is_none() {
		let Ok(pool) = ThreadPoolBuilder::new()
			.num_threads(threads)
			.thread_name(|n| format!("ap-npc-{n}"))
			.build()
		else {
			return 0;
		};
		let _ = POOL.set(pool);
	}

	current().map_or(0, ThreadPool::current_num_threads)
}
