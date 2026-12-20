use super::{
	outcome::{Decision, Kind},
	Actor,
};

const BREAK_LOCATIONS: i64 = 4;
const CANTEEN_BIT: u32 = 4;
const BLOCK_MINUTES: i64 = 2 * 60;

impl Actor<'_> {
	/// Во время перемены сначала проверяем обед. Биты 0–3 соответствуют
	/// помещениям кампуса, бит 4 отвечает за доступность столовой.
	pub(super) fn campus_break(&self, base: i64, minute: i64, next_hour: i64) -> Decision {
		let now = self.now;
		let start = base + self.campus_meal_start;
		let end = start + self.campus_meal_duration;

		if start <= now && now < end {
			return Decision::new(Kind::SchoolMeal, end, (self.campus_mask >> CANTEEN_BIT) & 1);
		}

		let offset = (self
			.draws
			.unit(&format!("campus-break:{}", minute / BLOCK_MINUTES))
			* BREAK_LOCATIONS as f64) as i64;
		let place = (0..BREAK_LOCATIONS)
			.map(|i| (offset + i) % BREAK_LOCATIONS)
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
