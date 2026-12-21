"""Порядок вложенных значений в частично сжатых словарях NPC."""

# На 400 NPC обычно повторяется шесть сочетаний схемы и оставшихся полей.
_MAX_SCHEMAS = 32
_MAX_FIELDS = 512


class PageOrder:
	"""Запоминает только порядок строковых ключей. Значения всегда читает вызывающий."""

	def __init__(self, records):
		self._records = records
		self._schemas = {}

	def matches(self, value):
		"""Разрешает dict.values только при совпадении с порядком child_values."""
		records = self._records
		kind = type(value)
		if (
			id(value) not in records._pages
			or kind.values is not records._child_values_view
			or kind.__iter__ is not records._iter
			or kind.__getitem__ is not records._getitem
			or getattr(records.child_values, "__globals__", None) is not vars(records)
		):
			return False

		page = records._page(value)
		if page is None or type(page) is not records._Page:
			return False

		order = page.order
		if type(order) is not tuple or type(page.order_set) is not frozenset:
			return False
		if len(order) > _MAX_FIELDS or dict.__len__(value) > _MAX_FIELDS:
			return False
		keys = tuple(dict.__iter__(value))
		if any(type(key) is not str for key in keys):
			return False

		# У разных владельцев с одной схемой могут отличаться горячие поля.
		# Сильная ссылка на кортеж схемы исключает повторное использование адреса.
		known = self._schemas.get(id(order))
		if (
			known is not None
			and known[0] is order
			and known[1] is page.order_set
			and known[2] == keys
		):
			return True
		if any(type(key) is not str for key in order):
			return False

		# Повторяем обе части child_values, включая новые поля в конце.
		logical = [key for key in order if dict.__contains__(value, key)]
		logical.extend(key for key in keys if key not in page.order_set)
		if tuple(logical) != keys:
			return False

		if len(self._schemas) >= _MAX_SCHEMAS:
			self._schemas.clear()
		self._schemas[id(order)] = order, page.order_set, keys
		return True
