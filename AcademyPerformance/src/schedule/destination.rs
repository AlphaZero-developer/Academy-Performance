use super::Actor;

// Отрицательные значения зарезервированы адаптером. Остальные — индексы мест.
const HOME: i64 = -1;
const SPECIAL_BEACH: i64 = -2;

impl Actor<'_> {
	/// Сначала пробуем взвешенный выбор, затем открытые места в порядке предпочтения.
	pub(super) fn destination(&self, day: i64, block: usize) -> i64 {
		let count = self.weights.len();
		let mut place = HOME;

		if count > 0 && (!matches!(block, 0 | 6) || self.chronotype == 1) {
			let label = if self.draws.unit(&format!("minor:{day}:{block}")) < 0.20 {
				format!("leisure-minor:{day}:{block}")
			} else {
				format!("leisure-block:{block}")
			};

			let mut point = self.draws.unit(&label) * self.weight_sum;
			let selected = (0..count)
				.find(|&j| {
					point -= self.weights[j];
					point < 0.0
				})
				.unwrap_or(count - 1);

			if let Some(idx) = std::iter::once(selected)
				.chain(0..count)
				.find(|&j| self.place_mask & (1 << j) != 0)
			{
				place = idx as i64;

				if place == self.beach_index
					&& self.beach_allowed
					&& self.special_beach_open
					&& self.draws.unit(&format!("nudist:{day}:{block}")) < 0.5
				{
					place = SPECIAL_BEACH;
				}
			}
		}

		place
	}
}
