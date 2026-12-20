use super::{
	outcome::{Decision, Kind},
	Actor,
};

impl Actor<'_> {
	/// Во время перемены сначала проверяем обед. Биты 0–3 соответствуют
	/// помещениям кампуса, бит 4 отвечает за доступность столовой.
	pub(super) fn campus_break(&self, base: i64, minute: i64, next_hour: i64) -> Decision {
		let now = self.now;
		let start = base + self.campus_meal_start;
		let end = start + self.campus_meal_duration;

		if start <= now && now < end {
			return Decision::new(Kind::SchoolMeal, end, (self.campus_mask >> 4) & 1);
		}

		let offset = (self.draws.unit(&format!("campus-break:{}", minute / 120)) * 4.0) as i64;
		let place = (0..4)
			.map(|i| (offset + i) % 4)
			.find(|i| self.campus_mask & (1 << i) != 0)
			.unwrap_or(0);
		Decision::new(
			Kind::SchoolBreak,
			if start > now {
				next_hour.min(start)
			} else {
				next_hour
			},
			place,
		)
	}
}
