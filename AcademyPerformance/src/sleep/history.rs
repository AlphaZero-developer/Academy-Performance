use super::pressure::{clip, pressure};
use super::Vitals;
use crate::schedule::Actor;
use crate::time::{merge, subtract, total, Intervals, DAY};

const HISTORY_WINDOW: i64 = 2 * DAY;
const DETAILED_WINDOW: i64 = 3 * DAY;

pub(crate) struct SleepState {
	pub logs: Intervals,
	pub known: bool,
	pub rest: f64,
	pub first: Vitals,
	pub repeated: Vitals,
}

impl Actor<'_> {
	pub(crate) fn advance(&self) -> SleepState {
		let now = self.now;
		let last = self.last_update;
		let mut from = if self.initial { now - DAY } else { last };
		let known = self.known_history || now > from;
		let locked = (self.locked || self.previously_locked) && !self.initial;
		let need = self.need;
		let mut pressure_before = clip(self.pressure);
		let previous = &self.sleep_log;
		let mut logs = merge(previous.clone(), now - HISTORY_WINDOW, now);
		let mut credited = Intervals::new();

		if now > from && !locked {
			// Для дней старше трёх суток учитываем средний дефицит сна.
			if now - from > DETAILED_WINDOW {
				let daily = subtract(self.sleep(0, DAY), self.work(0, DAY));
				let recent = now - DETAILED_WINDOW;
				pressure_before = clip(
					pressure_before
						+ (recent - from) as f64 * (need - total(&daily, DAY) as f64) / DAY as f64,
				);
				from = recent;
			}
			credited = self.credited_sleep(from, last);
		}

		let current_pressure =
			pressure(pressure_before, from, now, &credited, need, self.precise);
		let normal = pressure(
			0.0,
			now - HISTORY_WINDOW,
			now,
			&self.sleep(now - HISTORY_WINDOW, now),
			need,
			false,
		);

		logs.extend(credited);
		logs = merge(logs, now - HISTORY_WINDOW, now);

		let rest = total(&logs, now) as f64;
		let first = Vitals::calculate(current_pressure, normal, rest, need);

		// После применения решения Ren’Py повторяет расчёт в ту же минуту
		// с уже округлённым давлением сна.
		let repeated = Vitals::calculate(first.pressure, normal, rest, need);
		SleepState {
			logs,
			known,
			rest,
			first,
			repeated,
		}
	}

	fn credited_sleep(&self, from: i64, last: i64) -> Intervals {
		let now = self.now;
		let mut exclusions = self.work(from, now);

		if !self.observed_asleep && self.observed_until > last {
			exclusions.push((last, self.observed_until));
		}

		let awake = if self.awake_until > from && self.awake_until > self.awake_since {
			smallvec::smallvec![(self.awake_since, self.awake_until)]
		} else {
			Intervals::new()
		};
		exclusions.extend_from_slice(&awake);
		let mut credited = subtract(self.sleep(from, now), exclusions);
		credited = subtract(
			credited.clone(),
			self.exclude_lessons(from, now, &self.sleep_log, &credited),
		);

		if self.observed_asleep {
			let observed = merge(
				smallvec::smallvec![(last, self.observed_until.min(now))],
				from,
				now,
			);
			credited.extend(subtract(subtract(observed, awake), self.work(from, now)));
			credited = merge(credited, from, now);
		}

		credited
	}
}
