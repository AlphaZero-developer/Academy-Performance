//! Проверки протокола и независимости результата от разбиения списка между потоками.
use super::batch;
use crate::ffi::{input, Input, Output};
use rayon::ThreadPoolBuilder;

fn resident(id: usize) -> Input {
	let mut row = [0.0; 80];
	row[0] = id as f64;
	row[1] = 12060.0;
	row[5] = 12060.0;
	row[10] = 12120.0;
	row[12] = 480.0;
	row[13] = 1320.0;
	row[14] = 480.0;
	row[15] = (id % 101) as f64;
	row[17] = 1.0;
	row[18] = -1.0;
	row[22..27].copy_from_slice(&[750.0, 30.0, 780.0, 30.0, -999999.0]);
	row[36..41].copy_from_slice(&[31.0, 2.0, 0.0, 3.0, -1.0]);
	row[43..45].copy_from_slice(&[1.1, 0.75]);
	row[79] = 1.0;
	row
}

fn run(rows: &[Input], workers: usize) -> Vec<Output> {
	let mut out = vec![[0.0; 44]; rows.len()];
	let pool = ThreadPoolBuilder::new()
		.num_threads(workers)
		.build()
		.unwrap();
	pool.install(|| batch::process(rows, &mut out, 12120));
	out
}

#[test]
fn parallel_rows_match_in_order() {
	let rows: Vec<_> = (1..=400).map(resident).collect();
	let expected = run(&rows, 1);
	assert!(expected.iter().all(|row| row[43] == 1.0));
	for count in [2, 4, 6, 8, 12] {
		assert_eq!(expected, run(&rows, count));
	}
}

#[test]
fn oversized_input_is_rejected_without_truncation() {
	for field in [37, 42] {
		let mut row = resident(1);
		row[field] = 13.0;
		assert!(input::decode(&row, 12120).is_none());
	}
}

#[test]
fn stale_output_is_invalidated_per_actor() {
	let mut rows = [resident(1), resident(2), resident(3)];
	let mut output = run(&rows, 2);
	rows[1][12] = f64::NAN;
	batch::process(&rows, &mut output, 12120);
	assert_eq!(
		output.iter().map(|row| row[43]).collect::<Vec<_>>(),
		[1.0, 0.0, 1.0]
	);
}

#[test]
fn packed_and_direct_weights_match() {
	let mut packed = resident(2);
	packed[37] = 3.0;
	packed[43..46].copy_from_slice(&[1.0, 0.1, 0.1]);
	let mut direct = packed;
	direct[79] = 0.0;
	direct[38] = 1.2;
	let decode = |row| input::decode(row, 12120).unwrap().weight_sum;
	assert_eq!(decode(&packed), decode(&direct));
}
