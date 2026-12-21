"""Обход графа rollback в Ren'Py 8.4.1 без исключений на каждом числе."""

from . import containers

_MIN_BRANCH = 16
_SCALARS = (str, bytes, int, float, bool, type(None), complex)
_SEQUENCES = (tuple, list, set, frozenset)
_ITEMS = type({}.items())


def _scalar_keys(records, obj):
	# У стороннего представления могут быть дополнительные ключи и значения.
	kind = type(obj)
	if (
		kind is not records._api.revertable.RevertableDict
		or kind.values is not records._child_values_view
		or kind.__iter__ is not records._iter
		or kind.__getitem__ is not records._getitem
	):
		return False
	page = records._page(obj)
	return all(type(key) in _SCALARS for key in page.order) and all(
		type(key) in _SCALARS for key in dict.__iter__(obj)
	)


def build(rollback, records=None, *, pruning=False, reach=None):
	"""Возвращает обходчик для штатного словаря достижимости Ren'Py."""

	api = getattr(records, "_api", None) if pruning else None
	mapping = api.revertable.RevertableDict if api else None
	sequence = api.revertable.RevertableList if api else None

	kinds = containers.scan_types(mapping, sequence) if reach and api else None

	def covered(obj, reachable):
		# У малого контейнера проверки перед переходом через ctypes дороже обхода.
		return (
			kinds is not None
			and len(obj) >= _MIN_BRANCH
			and containers.standard_rollback(records, mapping, sequence)
			and reach(obj, reachable, records._pages, kinds) == 1
		)

	def is_sequence(obj, kind):
		# В журнале десятки тысяч пар (поле, значение). Сам кортеж
		# исключён из целей очистки в purge._supported.
		return kind is list or kind is tuple or (
			kind is sequence
			and sequence.__iter__ is list.__iter__
			and sequence.__len__ is list.__len__
			and not hasattr(sequence, "values")
			and not vars(obj)
		)

	def plain_mapping(obj, kind, identity):
		# Обычные словари не содержат полей экземпляра. У RevertableDict
		# сначала исключаем страницы и дополнительные атрибуты.
		return kind is dict or (
			kind is mapping
			and identity not in records._pages
			and mapping.__len__ is records._len
			and mapping.__iter__ is records._iter
			and mapping.values is records._child_values_view
			and records._originals["__len__"] is dict.__len__
			and not vars(obj)
		)

	def visit(obj, reachable, wait):
		if wait:
			wait()

		kind = type(obj)
		if pruning:
			if kind in _SCALARS:
				return
			if kind is tuple and len(obj) == 2:
				if type(obj[0]) in _SCALARS and type(obj[1]) in _SCALARS:
					return

		identity = id(obj)
		if identity in reachable:
			return
		# В журнале важна идентичность даже для листьев графа.
		reachable[identity] = obj
		if pruning and wait is None and is_sequence(obj, kind):
			if covered(obj, reachable):
				return
			try:
				for child in obj:
					if type(child) is tuple and len(child) == 2 and type(child[0]) is str:
						if type(child[1]) in _SCALARS:
							continue
					if type(child) not in _SCALARS:
						visit(child, reachable, None)
			except Exception:
				pass
			return

		if pruning and wait is None and plain_mapping(obj, kind, identity):
			if not dict.__len__(obj) or covered(obj, reachable):
				return
			try:
				for key in obj.__iter__():
					if type(key) is not str and type(key) not in _SCALARS:
						visit(key, reachable, None)
			except Exception:
				pass
			try:
				for child in obj.values():
					if type(child) not in _SCALARS:
						visit(child, reachable, None)
			except Exception:
				pass
			return
		if kind in _SCALARS:
			return
		if isinstance(obj, rollback.NOROLLBACK_TYPES):
			return

		# У наследников контейнеров могут быть свои атрибуты и методы итерации.
		plain_sequence = kind in _SEQUENCES
		if kind is not dict and not plain_sequence:
			try:
				excluded = getattr(obj, "nosave", None)
				if excluded is None:
					for child in vars(obj).values():
						visit(child, reachable, wait)
				else:
					excluded = getattr(obj, "noreach", excluded)
					for key, child in vars(obj).items():
						if key not in excluded:
							visit(child, reachable, wait)
			except Exception:
				# Движок допускает объекты без __dict__ и частично доступные поля.
				pass

		if isinstance(obj, (str, bytes)):
			return
		try:
			if not len(obj):
				return
		except Exception:
			return

		# В карте скаляров нет обратных вызовов, способных изменить страницу.
		# Если движок передал wait, сохраняем пошаговую проверку версии.
		if not wait and records is not None and identity in records._pages and records._page(obj):
			if pruning and _scalar_keys(records, obj):
				# В холодных полях только скаляры. Штатный child_values
				# отслеживает смену версии и порядок оставшихся значений.
				try:
					for value in records.child_values(obj):
						if type(value) not in _SCALARS:
							visit(value, reachable, wait)
				except Exception:
					pass
				return

			items = records.snapshot_items(obj, scalar_only=True)
			if type(items) is _ITEMS:
				if pruning:
					return
				for key, _ in items:
					reachable.setdefault(id(key), key)
				for _, value in items:
					reachable.setdefault(id(value), value)
				return

		# Сбой итератора ключей не отменяет отдельный проход по значениям.
		try:
			for child in obj.__iter__():
				if not wait and type(child) in _SCALARS:
					if not pruning:
						reachable.setdefault(id(child), child)
				else:
					visit(child, reachable, wait)
		except Exception:
			pass
		if not plain_sequence:
			try:
				for child in obj.values():
					if not wait and type(child) in _SCALARS:
						if not pruning:
							reachable.setdefault(id(child), child)
					else:
						visit(child, reachable, wait)
			except Exception:
				pass

	return visit
