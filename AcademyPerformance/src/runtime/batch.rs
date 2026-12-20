use rayon::prelude::*;

use crate::ffi::{input, output, Input, Output};
use crate::schedule;

/// Каждый поток записывает только свою строку. Порядок NPC сохраняется.
pub(crate) fn process(inputs: &[Input], outputs: &mut [Output], now: i64) {
	inputs
		.par_iter()
		.zip(outputs.par_iter_mut())
		.for_each(|(source, target)| {
			output::invalidate(target);
			let Some(actor) = input::decode(source, now) else {
				return;
			};
			let result = schedule::evaluate(&actor);
			output::write(target, result);
		});
}
