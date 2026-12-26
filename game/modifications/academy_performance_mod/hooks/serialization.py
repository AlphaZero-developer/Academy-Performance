"""Локальные правила pickle для штатных контейнеров Ren'Py 8.6.2."""

import copyreg
import functools
import gc
import io
import pickle
import threading
from contextvars import ContextVar

from .. import diagnostics
from . import frozen, history_columns, replace


def _standard(kind, base):
	return (
		kind not in copyreg.dispatch_table
		and kind.__bases__ == (base,)
		and kind.__reduce__ is object.__reduce__
		and kind.__getstate__ is object.__getstate__
		and kind.__getattribute__ is base.__getattribute__
		and not hasattr(kind, "__getnewargs__")
		and not hasattr(kind, "__getnewargs_ex__")
	)


def reducers(api, records):
	"""Возвращает таблицу для одного снимка или None при сторонних методах."""
	mapping = api.revertable.RevertableDict
	sequence = api.revertable.RevertableList
	if not (
		_standard(mapping, dict)
		and _standard(sequence, list)
		and mapping.__reduce_ex__ is records._reduce
		and records._originals.get("__reduce_ex__") is object.__reduce_ex__
		and mapping.items is records._snapshot_items_view
		and records._originals.get("items") is dict.items
		and sequence.__reduce_ex__ is object.__reduce_ex__
		and sequence.__iter__ is list.__iter__
	):
		return None

	def dictionary(value):
		# Страница содержит скрытые поля. Для неё обязательна редукция игры.
		if records._page(value) is not None:
			return records._reduce(value, pickle.HIGHEST_PROTOCOL)
		state = object.__getstate__(value)
		return copyreg.__newobj__, (mapping,), state, None, iter(dict.items(value))

	def items(value):
		return copyreg.__newobj__, (sequence,), object.__getstate__(value), iter(value), None

	table = copyreg.dispatch_table.copy()
	table[mapping] = dictionary
	table[sequence] = items
	return table


def dump(data, output, table):
	"""Пишет одну запись штатным протоколом. Ошибки передаются вызывающему коду."""
	writer = pickle.Pickler(output, protocol=pickle.HIGHEST_PROTOCOL)
	writer.dispatch_table = table
	writer.dump(data)


def install(api, cleanup, records, codec, prepare, columns=None, background=None, frames=None):
	"""Ограничивает отдельный Pickler записью корней активного снимка."""
	original = api.loadsave.dump
	if original is not codec.dump or codec.pickle is not pickle or codec.PROTOCOL != 5:
		return prepare
	active = ContextVar("academy_save", default=False)
	pending = ContextVar("academy_freeze", default=None)
	write = diagnostics.measure_ui(api.write_log, "history dump", dump)

	@functools.wraps(original)
	def serialize(o, f, highest=False):
		if (
			active.get()
			and type(f) is io.BytesIO
			and type(o) is tuple
			and len(o) == 2
			and o[1] is api.game.log
			and codec.PROTOCOL == pickle.HIGHEST_PROTOCOL
		):
			table = reducers(api, records)
			if table is not None:
				target = pending.get()
				if target is not None and not target and not f.tell():
					graph = background[1](o)
					if graph is not None:
						target.append(graph)
						return
				if columns is not None:
					history_columns.register(table, *columns)
				# При ошибке нельзя писать второй поток поверх частичного снимка.
				return write(o, f, table)
		return original(o, f, highest)

	@functools.wraps(prepare)
	def record(*args, **kwargs):
		# Временные пары журнала живут до restore. Автоматический сборщик
		# многократно обходит их до освобождения, включая старшие поколения.
		# Явную сборку Ren'Py в idle_frame и пороги движка не меняем.
		pause_gc = (
			getattr(api.config, "manage_gc", False)
			and threading.current_thread() is threading.main_thread()
			and gc.isenabled()
		)
		target = background[0].get() if background and not active.get() else None
		token = active.set(True)
		scope = pending.set(target)
		try:
			if pause_gc:
				gc.disable()
			if frames and target is not None:
				result = frames(prepare, pause_gc, *args, **kwargs)
			else:
				result = prepare(*args, **kwargs)
			if target:
				return frozen.PendingRecord(result, target.pop())
			return result
		finally:
			pending.reset(scope)
			active.reset(token)
			if pause_gc:
				gc.enable()

	replace(cleanup, api.loadsave, "dump", serialize)
	return record
