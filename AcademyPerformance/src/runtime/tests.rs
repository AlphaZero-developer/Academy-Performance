//! Проверки протокола и независимости результата от разбиения списка между потоками.
use super::batch;
use crate::ffi::layout::{request, response, UNKNOWN_DAY};
use crate::ffi::{input, Input, Output};
use crate::time::DAY;
use rayon::ThreadPoolBuilder;

const NOW: i64 = 8 * DAY + 10 * 60;

fn resident(id: usize) -> Input {
	let mut row = [0.0; request::WIDTH];
	row[request::ACTOR_ID] = id as f64;
	row[request::UPDATED_AT] = (NOW - 60) as f64;
	row[request::AWAKE_SINCE] = (NOW - 60) as f64;
	row[request::OBSERVED_UNTIL] = NOW as f64;
	row[request::SLEEP_NEED] = 480.0;
	row[request::SLEEP_START] = 1320.0;
	row[request::SLEEP_DURATION] = 480.0;
	row[request::RESPONSIBILITY] = (id % 101) as f64;
	row[request::STUDENT] = 1.0;
	row[request::WORK_START] = -1.0;
	row[request::MEAL_START] = 750.0;
	row[request::MEAL_DURATION] = 30.0;
	row[request::CAMPUS_MEAL_START] = 780.0;
	row[request::CAMPUS_MEAL_DURATION] = 30.0;
	row[request::ATTENDANCE_DAY] = UNKNOWN_DAY;
	row[request::CAMPUS_MASK] = 0b11111 as f64;
	row[request::PLACE_COUNT] = 2.0;
	row[request::PLACE_MASK] = 0b11 as f64;
	row[request::BEACH_INDEX] = -1.0;
	row[request::WEIGHTS..request::WEIGHTS + 2].copy_from_slice(&[1.1, 0.75]);
	row[request::NATIVE_PACK] = 1.0;
	row
}

fn run(rows: &[Input], workers: usize) -> Vec<Output> {
	let mut out = vec![[0.0; response::WIDTH]; rows.len()];
	let pool = ThreadPoolBuilder::new()
		.num_threads(workers)
		.build()
		.unwrap();
	pool.install(|| batch::process(rows, &mut out, NOW));
	out
}

#[test]
fn parallel_rows_match_in_order() {
	let rows: Vec<_> = (1..=400).map(resident).collect();
	let expected = run(&rows, 1);
	assert!(expected.iter().all(|row| row[response::VALID] == 1.0));
	for count in [2, 4, 6, 8, 12] {
		assert_eq!(expected, run(&rows, count));
	}
}

#[test]
fn oversized_input_is_rejected_without_truncation() {
	for field in [request::PLACE_COUNT, request::SLEEP_COUNT] {
		let mut row = resident(1);
		row[field] = 13.0;
		assert!(input::decode(&row, NOW).is_none());
	}
}

#[test]
fn stale_output_is_invalidated_per_actor() {
	let mut rows = [resident(1), resident(2), resident(3)];
	let mut output = run(&rows, 2);
	rows[1][request::SLEEP_NEED] = f64::NAN;
	batch::process(&rows, &mut output, NOW);
	assert_eq!(
		output
			.iter()
			.map(|row| row[response::VALID])
			.collect::<Vec<_>>(),
		[1.0, 0.0, 1.0]
	);
}

#[test]
fn packed_and_direct_weights_match() {
	let mut packed = resident(2);
	packed[request::PLACE_COUNT] = 3.0;
	packed[request::WEIGHTS..request::WEIGHTS + 3].copy_from_slice(&[1.0, 0.1, 0.1]);
	let mut direct = packed;
	direct[request::NATIVE_PACK] = 0.0;
	direct[request::WEIGHT_SUM] = 1.2;
	let decode = |row| input::decode(row, NOW).unwrap().weight_sum;
	assert_eq!(decode(&packed), decode(&direct));
}
