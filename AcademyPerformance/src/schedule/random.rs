use blake2::{digest::consts::U8, Blake2s, Digest};

/// Совпадает с _unit() в academy_npc_routines.py. Результат зависит от
/// идентификатора и метки события, поэтому порядок работы потоков неважен.
pub(crate) struct Draws(Blake2s<U8>);

// Эталон делит беззнаковое 64-битное значение на 2^64.
const DRAW_RANGE: f64 = 18_446_744_073_709_551_616.0;

impl Draws {
	pub(crate) fn for_actor(id: i64) -> Self {
		let mut prefix = Blake2s::<U8>::new();
		prefix.update(format!("npc{id}:"));
		Self(prefix)
	}

	pub(crate) fn unit(&self, label: &str) -> f64 {
		let mut hash = self.0.clone();
		hash.update(label.as_bytes());
		u64::from_be_bytes(hash.finalize().into()) as f64 / DRAW_RANGE
	}
}
