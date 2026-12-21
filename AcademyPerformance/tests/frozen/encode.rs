//! Изолированный тест протокола pickle 5 для списка пар.
//! Индексы memo локальны этому списку. Вставлять его в готовый слот нельзя.
use std::collections::HashMap;

pub enum Atom {
	Null,
	Bool(bool),
	Int(i64),
	Float(f64),
	Text(u32),
}

pub struct Snapshot {
	pub strings: Vec<Vec<u8>>,
	pub rows: Vec<(u32, Atom, Atom)>,
}

#[derive(Hash, PartialEq, Eq)]
enum Key {
	Text(u32),
	Pair(u32),
}

struct Writer {
	data: Vec<u8>,
	memo: HashMap<Key, u32>,
}

impl Writer {
	fn reused(&mut self, key: &Key) -> bool {
		let Some(&index) = self.memo.get(key) else {
			return false;
		};
		if index <= u8::MAX as u32 {
			self.data.extend([b'h', index as u8]);
		} else {
			self.data.push(b'j');
			self.data.extend(index.to_le_bytes());
		}
		true
	}

	fn remember(&mut self, key: Key) {
		self.data.push(0x94); // MEMOIZE
		self.memo.insert(key, self.memo.len() as u32);
	}

	fn atom(&mut self, value: Atom, strings: &[Vec<u8>]) {
		match value {
			Atom::Null => self.data.push(b'N'),
			Atom::Bool(value) => self.data.push(if value { 0x88 } else { 0x89 }),
			Atom::Int(value) if (0..256).contains(&value) => {
				self.data.extend([b'K', value as u8])
			}
			Atom::Int(value) => {
				self.data.extend([0x8a, 8]); // LONG1 со знаком
				self.data.extend(value.to_le_bytes());
			}
			Atom::Float(value) => {
				self.data.push(b'G');
				self.data.extend(value.to_be_bytes());
			}
			Atom::Text(id) => {
				if self.reused(&Key::Text(id)) {
					return;
				}
				let bytes = &strings[id as usize];
				self.data.push(b'X');
				self.data.extend((bytes.len() as u32).to_le_bytes());
				self.data.extend(bytes);
				self.remember(Key::Text(id));
			}
		}
	}
}

/// Запускается без GIL. Только собственные данные, ссылок на CPython нет.
pub fn serialize(snapshot: Snapshot) -> Vec<u8> {
	let mut writer = Writer {
		data: vec![0x80, 5, b']'],
		memo: HashMap::with_capacity(snapshot.rows.len() + snapshot.strings.len()),
	};
	for (id, left, right) in snapshot.rows {
		if !writer.reused(&Key::Pair(id)) {
			writer.atom(left, &snapshot.strings);
			writer.atom(right, &snapshot.strings);
			writer.data.push(0x86); // TUPLE2
			writer.remember(Key::Pair(id));
		}
		writer.data.push(b'a');
	}
	writer.data.push(b'.');
	writer.data
}
