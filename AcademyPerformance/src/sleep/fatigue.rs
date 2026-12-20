use super::pressure::round;

pub(crate) struct Vitals {
	pub pressure: f64,
	pub debt: f64,
	pub fatigue: f64,
	pub integer_mask: u8,
}

impl Vitals {
	pub(super) fn calculate(pressure: f64, normal: f64, rest: f64, need: f64) -> Self {
		let debt = (pressure - normal).max(0.0);
		let fatigue =
			(25.0 * pressure / need + 80.0 * debt / need + 25.0 * (1.0 - rest / need).max(0.0))
				.clamp(0.0, 100.0);

		// min/max в Python возвращают целое на границе. Отличаем его от
		// вещественного значения, которое округлилось до нуля.
		let integer_mask = u8::from(pressure == 0.0 || pressure == super::MAX_PRESSURE)
			| (u8::from(debt == 0.0) << 1)
			| (u8::from(fatigue == 0.0 || fatigue == 100.0) << 2);

		Self {
			pressure: round(pressure),
			debt: round(debt),
			fatigue: round(fatigue),
			integer_mask,
		}
	}
}
