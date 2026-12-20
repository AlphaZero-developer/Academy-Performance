use crate::time::Intervals;

pub(super) fn clip(value: f64) -> f64 {
	value.clamp(0.0, super::MAX_PRESSURE)
}

/// При пограничных значениях сохраняем округление Python до тысячных.
pub(super) fn round(value: f64) -> f64 {
	let scaled = value * 1000.0;

	if scaled.fract() == 0.5 {
		format!("{value:.3}").parse().unwrap()
	} else {
		scaled.round_ties_even() / 1000.0
	}
}

pub(super) fn pressure(
	mut pressure: f64,
	mut cursor: i64,
	end: i64,
	sleep: &Intervals,
	need: f64,
	precise: bool,
) -> f64 {
	let rate = need / crate::time::DAY as f64;
	// Для непрерывного движения часов игра округляет каждый промежуточный шаг.
	if precise && end - cursor <= 60 {
		for minute in cursor..end {
			pressure = clip(
				pressure
					+ if sleep
						.iter()
						.any(|&(start, stop)| start <= minute && minute < stop)
					{
						rate - 1.0
					} else {
						rate
					},
			);

			if minute + 1 < end {
				pressure = round(pressure);
			}
		}

		return pressure;
	}

	for &(start, stop) in sleep {
		pressure = clip(pressure + (start - cursor) as f64 * rate);
		pressure = clip(pressure + (stop - start) as f64 * (rate - 1.0));
		cursor = stop;
	}
	clip(pressure + (end - cursor) as f64 * rate)
}
