//! Изоляция изменяемых контейнеров до возврата из переносимого снимка.
use super::*;
use std::collections::HashMap;

struct Snapshot {
	types: Containers,
	reduce: Obj,
	pairs: Obj,
	// Удерживаем и источники, и копии. Временные результаты __getstate__
	// иначе могут освободиться до конца обхода и повторно занять тот же адрес.
	memo: HashMap<Obj, (Owned, Owned)>,
	// Вложенные словари дописывают свои поля после диапазона родителя.
	pending: Vec<(Obj, Obj)>,
}

impl Owned {
	fn into_raw(self) -> Obj {
		let value = self.0;
		std::mem::forget(self);
		value
	}

	fn checked(value: Obj) -> Option<Self> {
		(!value.is_null()).then(|| Self(value))
	}

	/// # Safety
	/// Заимствованная ссылка действительна под GIL. Drop снимает новую ссылку.
	unsafe fn retain(value: Obj) -> Self {
		Py_IncRef(value);
		Self(value)
	}
}

impl Snapshot {
	/// # Safety
	/// Все объекты удерживаются под GIL. Исходные контейнеры не меняются.
	unsafe fn remember(&mut self, source: Obj, copy: Obj) {
		self
			.memo
			.insert(source, (Owned::retain(source), Owned::retain(copy)));
	}

	/// # Safety
	/// Список является отдельной сильной копией. SetItem забирает ссылку,
	/// в том числе при ошибке. Размер копии не меняется во время рекурсии.
	unsafe fn items(&mut self, copy: Obj, depth: usize) -> Option<()> {
		let (items, len) = elements(copy, false);
		for i in 0..len {
			let item = *items.offset(i);
			if self.types.leaves.terminal(item) {
				continue;
			}
			let next = self.branch(item, depth)?;
			if PyList_SetItem(copy, i, next.into_raw()) != 0 {
				return None;
			}
		}
		Some(())
	}

	/// # Safety
	/// Под GIL источник удерживается вызывающей стороной. Если указан
	/// приёмник, он пуст и не доступен из графа. Вставляем только ключи
	/// точных встроенных типов без обратных вызовов Python.
	unsafe fn stage_fields(&mut self, source: Obj, target: Option<Obj>) -> Option<bool> {
		let mut pos = 0;
		let mut key = null_mut();
		let mut item = null_mut();
		while PyDict_Next(source, &mut pos, &mut key, &mut item) != 0 {
			if !self.types.leaves.terminal(key) {
				return Some(false);
			}
			if let Some(dict) = target {
				if PyDict_SetItem(dict, key, item) != 0 {
					return None;
				}
			}
			// Копия уже удерживает ключ и значение. До выхода из цикла
			// не вызываем редукцию, способную изменить исходный словарь.
			if !self.types.leaves.terminal(item) {
				self.pending.push((key, item));
			}
		}
		Some(true)
	}

	/// # Safety
	/// Проверенные ключи и значения удерживаются отдельным словарём под GIL.
	unsafe fn fields(&mut self, copy: Obj, start: usize, depth: usize) -> Option<()> {
		for index in start..self.pending.len() {
			let (key, item) = self.pending[index];
			let next = self.branch(item, depth)?;
			if PyDict_SetItem(copy, key, next.0) != 0 {
				return None;
			}
		}
		self.pending.truncate(start);
		Some(())
	}

	/// # Safety
	/// Под GIL source удерживается вызывающей стороной. Для стандартного
	/// контейнера Ren'Py proxy хранит только отдельную копию его содержимого.
	unsafe fn container(
		&mut self,
		source: Obj,
		proxy: Option<Owned>,
		depth: usize,
	) -> Option<Owned> {
		let kind = class(source);
		let list = kind == self.types.list || kind == self.types.sequence;
		let data = Owned::checked(if list {
			PyList_GetSlice(source, 0, PyList_Size(source))
		} else if kind == self.types.mapping {
			// PyDict_Copy у подкласса с заменённым __iter__ вызывает
			// _getitem для каждого поля. Страницы уже исключены в reduce.
			_PyDict_NewPresized(PyDict_Size(source))
		} else {
			PyDict_Copy(source)
		})?;
		let target = (kind == self.types.mapping).then_some(data.0);
		let start = self.pending.len();
		let physical = if target.is_some() { source } else { data.0 };
		if !list && !self.stage_fields(physical, target)? {
			self.pending.truncate(start);
			// Ключи со своим хешированием не вставляем в новый словарь.
			// Восстановление пар произойдёт при загрузке штатным SETITEMS.
			let pairs = Owned::checked(PyDict_Items(source))?;
			let shell = Owned::checked(PyObject_CallOneArg(self.pairs, kind))?;
			self.remember(source, shell.0);
			self.items(pairs.0, depth)?;
			return attach(shell, pairs);
		}
		self.remember(source, proxy.as_ref().unwrap_or(&data).0);
		if list {
			self.items(data.0, depth)?;
		} else {
			self.fields(data.0, start, depth)?;
		}
		if let Some(shell) = proxy {
			return attach(shell, data);
		}
		Some(data)
	}

	/// # Safety
	/// Не публикуем частично заполненный кортеж. Каждый элемент остаётся
	/// под GIL у источника, SetItem забирает отдельную ссылку даже при ошибке.
	unsafe fn tuple(&mut self, source: Obj, depth: usize) -> Option<Owned> {
		let len = PyTuple_Size(source);
		let copy = Owned::checked(PyTuple_New(len))?;
		for i in 0..len {
			let item = PyTuple_GetItem(source, i);
			let next = self.visit(item, depth)?;
			if PyTuple_SetItem(copy.0, i, next.into_raw()) != 0 {
				return None;
			}
		}
		// Цикл tuple -> list -> tuple мог завершить создание раньше.
		if let Some((_, previous)) = self.memo.get(&source) {
			return Some(Owned::retain(previous.0));
		}
		self.remember(source, copy.0);
		Some(copy)
	}

	/// # Safety
	/// Все заимствованные ссылки удерживаются родителем под GIL. Python
	/// вызывается только для редукции исходного объекта в основном потоке.
	unsafe fn visit(&mut self, source: Obj, depth: usize) -> Option<Owned> {
		if self.types.leaves.terminal(source) {
			return (depth <= 180).then(|| Owned::retain(source));
		}
		self.branch(source, depth)
	}

	/// # Safety
	/// Источник проверен на неизменяемые типы и удерживается родителем под GIL.
	/// При рекурсии заимствованные поля принадлежат отдельным копиям контейнеров.
	unsafe fn branch(&mut self, source: Obj, depth: usize) -> Option<Owned> {
		if depth > 180 {
			return None;
		}
		if let Some((_, copy)) = self.memo.get(&source) {
			return Some(Owned::retain(copy.0));
		}
		let kind = class(source);
		if kind == self.types.list || kind == self.types.dict {
			return self.container(source, None, depth + 1);
		}
		if kind == self.types.leaves.pair_type {
			return self.tuple(source, depth + 1);
		}

		let result = Owned::checked(PyObject_CallOneArg(self.reduce, source))?;
		if class(result.0) != self.types.leaves.pair_type || PyTuple_Size(result.0) != 2 {
			return None;
		}
		let shell = Owned::retain(PyTuple_GetItem(result.0, 0));
		let payload = PyTuple_GetItem(result.0, 1);
		if shell.0 == source {
			return Some(shell);
		}
		if payload == source && (kind == self.types.mapping || kind == self.types.sequence) {
			return self.container(source, Some(shell), depth + 1);
		}
		self.remember(source, shell.0);
		attach(shell, self.visit(payload, depth + 1)?)
	}
}

/// # Safety
/// Оболочка принадлежит снимку. SetAttr удерживает результат после Drop под GIL.
unsafe fn attach(shell: Owned, data: Owned) -> Option<Owned> {
	(PyObject_SetAttrString(shell.0, c"data".as_ptr(), data.0) == 0).then_some(shell)
}

/// Добавляет в output один снимок при успехе (1). Возвращает 0 для
/// неподдерживаемой формы, -1 при исключении Python. Частичный граф не выдаётся.
///
/// # Safety
/// PyDLL держит GIL и пять объектов до возврата. types соответствует
/// Containers::read, output отдельный пустой list. reduce возвращает пары
/// оболочки и её состояния, общими разрешены только глобальные имена.
#[no_mangle]
pub unsafe extern "C" fn ap_history_freeze(
	source: Obj,
	types: Obj,
	reduce: Obj,
	pairs: Obj,
	output: Obj,
) -> i32 {
	if PyTuple_Size(types) != 12 || PyList_Size(output) != 0 {
		return 0;
	}
	let mut graph = Snapshot {
		types: Containers::read(types),
		reduce,
		pairs,
		// Крупный журнал содержит десятки тысяч изменяемых контейнеров.
		memo: HashMap::with_capacity(65_536),
		pending: Vec::new(),
	};
	match graph.visit(source, 0) {
		Some(copy) if PyList_Append(output, copy.0) == 0 => 1,
		_ if PyErr_Occurred().is_null() => 0,
		_ => -1,
	}
}
