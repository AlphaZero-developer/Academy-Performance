"""Сверка обоих обходчиков со штатной реализацией локальной игры."""

import ast
import copy
import io
import pickle
import sys
import threading
import types
import zipfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
GAME = ROOT / "game"
sys.path[:0] = [str(GAME / "modifications/academy_performance_mod"), str(GAME / "python-packages")]

import academy_npc_persistence as stock
from ap_npc.hooks import archive, generation, history, reachability, snapshot


class Mapping(dict):
	pass


class Sequence(list):
	pass


class Group(set):
	pass


class Ignored:
	pass


class State:
	nosave = ("temporary",)
	noreach = ("extra",)


class Unusual:
	def __len__(self):
		return 1

	def __iter__(self):
		raise RuntimeError

	def values(self):
		return (self.visible,)

	__slots__ = ("visible",)


def stock_visit():
	source = ROOT / "renpy/rollback.py"
	tree = ast.parse(source.read_bytes())
	tree.body = [
		node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "reached"
	]
	env = {"NOROLLBACK_TYPES": (Ignored,)}
	exec(compile(tree, str(source), "exec"), env)
	return env["reached"]


def fixture():
	record = Mapping(id_npc=1, gender_npc=2, appearance=Mapping())
	record.extra = (1, 2, 3)
	owner = State()
	owner.temporary = Mapping(id_npc=2, gender_npc=1)
	owner.extra = Mapping(id_npc=3, gender_npc=2)
	unusual = Unusual()
	unusual.visible = Mapping(id_npc=4, gender_npc=1)
	root = Sequence(
		[record, record, owner, unusual, None, 1, False, 2.0, 3j, "имя", b"x", Ignored()]
	)
	root.extend((root, Group((0,)), frozenset((1,)), (record,)))
	return root


def check_reached():
	original = stock_visit()
	fast = reachability.build(SimpleNamespace(NOROLLBACK_TYPES=(Ignored,)))

	def trace(fn, value):
		seen = {}
		calls = []
		fn(value, seen, lambda: calls.append(len(seen)))
		return list(seen), calls

	root = fixture()
	assert trace(original, root) == trace(fast, root)


def check_containers():
	"""Сравниваем порядок достижимых целей, включая ссылки из ключей и атрибутов."""
	api = SimpleNamespace(revertable=SimpleNamespace(RevertableDict=Mapping, RevertableList=Sequence))
	records = SimpleNamespace(
		_api=api,
		_pages={},
		_len=dict.__len__,
		_iter=dict.__iter__,
		_child_values_view=dict.values,
		_originals={"__len__": dict.__len__},
	)
	engine = SimpleNamespace(NOROLLBACK_TYPES=(Ignored,))
	compact = reachability.build(engine, records, pruning=True)

	key = State()
	history = Sequence([("name", "a"), ("group", Mapping()), ("index", 1)])
	root = Mapping({key: history, "alias": history})
	history.append(root)
	nested = Sequence()
	nested.extra = Mapping()
	history.append(nested)
	hidden = Mapping()
	hidden.extra = Sequence()
	history.append(hidden)
	unusual = Unusual()
	unusual.visible = Mapping()
	history.append(unusual)

	def targets(visit):
		seen = {}
		visit(root, seen, None)
		return [identity for identity, obj in seen.items() if isinstance(obj, (Mapping, Sequence, State))]

	expected = targets(stock_visit())
	assert len(expected) == 9
	assert targets(compact) == expected

	# Дополнительный рекурсивный вызов на каждом уровне теряет конец цепочки.
	leaf = Mapping()
	chain = leaf
	for _ in range(sys.getrecursionlimit() * 2 // 3):
		chain = [chain]
	seen = {}
	compact(chain, seen, None)
	assert seen[id(leaf)] is leaf


def check_native_reach():
	from ap_npc.bridge.library import open_library
	from ap_npc.hooks import containers

	dll, _ = open_library(GAME / "modifications/academy_performance_mod")
	kinds = containers.scan_types(Mapping, Sequence)
	pages = {}
	child = Mapping(leaf=Sequence([0, "", False]))
	root = Sequence([("first", child), child, {"again": child}] * 20)
	root.append(root)
	before = sys.getrefcount(child)
	reached = {id(root): root}
	assert dll.history_reach(root, reached, pages, kinds) == 1
	assert reached[id(child)] is child
	assert reached[id(child["leaf"])] is child["leaf"]
	assert sys.getrefcount(child) == before + 1
	del reached
	assert sys.getrefcount(child) == before

	# Часть ветки уже посещена. Отказ должен убрать только новые адреса.
	extra = Mapping()
	extra.hidden = Mapping()
	page = Mapping()
	pages[id(page)] = object()
	deep = []
	for _ in range(60):
		deep = [deep]
	for unsupported in (extra, page, deep, {object(): Mapping()}, Unusual()):
		branch = [child, unsupported]
		seen = {id(branch): branch, id(child["leaf"]): child["leaf"]}
		expected = list(seen)
		assert dll.history_reach(branch, seen, pages, kinds) == 0
		assert list(seen) == expected

	api = SimpleNamespace(revertable=SimpleNamespace(RevertableDict=Mapping, RevertableList=Sequence))
	records = SimpleNamespace(
		_api=api,
		_pages={},
		_len=dict.__len__,
		_iter=dict.__iter__,
		_getitem=dict.__getitem__,
		_contains=dict.__contains__,
		_child_values_view=dict.values,
		_originals={
			name: getattr(dict, name) for name in ("__iter__", "__len__", "__contains__", "values")
		},
	)
	rollback = SimpleNamespace(NOROLLBACK_TYPES=(Ignored,))
	assert containers.standard_rollback(records, Mapping, Sequence)
	compact = reachability.build(rollback, records, pruning=True)
	native = reachability.build(rollback, records, pruning=True, reach=dll.history_reach)
	for value in (root, [child, extra] * 16, Mapping({i: [child] for i in range(24)})):
		expected = {}
		actual = {}
		compact(value, expected, None)
		native(value, actual, None)
		assert list(expected) == list(actual)


def check_purge_comparison():
	from purge_compare import compare

	items = [(object(), []), (object(), [])]
	entry = SimpleNamespace(objects=items[:], purged=False)
	log = SimpleNamespace(log=[entry])
	original = entry.objects

	def purge():
		assert not entry.purged
		assert entry.objects is original and entry.objects == items
		entry.purged = True
		del entry.objects[1:]

	result = compare(log, purge, purge)
	assert result["before"] == 2 and result["after"] == 1
	assert entry.objects is original and original == items and not entry.purged
	try:
		compare(log, purge, lambda: None)
	except AssertionError:
		assert entry.objects is original and original == items and not entry.purged
	else:
		raise AssertionError("Стенд пропустил расхождение при очистке")


def check_purge():
	from contextlib import ExitStack
	from ap_npc.hooks import purge

	engine = types.ModuleType("test_rollback")
	source = ROOT / "renpy/rollback.py"
	tree = ast.parse(source.read_bytes())
	methods = []
	for node in tree.body:
		if isinstance(node, ast.FunctionDef) and node.name in ("reached", "reached_vars"):
			methods.append(node)
		if isinstance(node, ast.ClassDef) and node.name in ("Rollback", "RollbackLog"):
			node.bases = []
			node.body = [
				fn
				for fn in node.body
				if isinstance(fn, ast.FunctionDef) and fn.name == "purge_unreachable"
			]
			methods.append(node)
	tree.body = methods
	api = SimpleNamespace(
		write_log=print,
		game=SimpleNamespace(contexts=[]),
		python=SimpleNamespace(StoreModule=Ignored),
	)
	vars(engine).update(renpy=api, types=types, io=io, SlottedNoRollback=Ignored, deleted=object())
	exec(compile(tree, str(source), "exec"), vars(engine))

	first, second, removed = Mapping(), Mapping(), Mapping()
	root = {"owner": first, "history": [("name", "a"), ("number", 0)]}
	rows = [(second, []), (removed, []), (first, [("child", second)])]

	def run(items, wait=None):
		log = engine.RollbackLog()
		entry = engine.Rollback()
		log.log = [entry]
		entry.objects = items[:]
		entry.stores = {}
		entry.purged = False
		entry.context = SimpleNamespace(
			info=None,
			music=None,
			movie=None,
			modes=[],
			dynamic_stack=[],
			scene_lists=SimpleNamespace(get_all_displayables=lambda: []),
		)
		log.purge_unreachable(root, wait)
		return [id(obj) for obj, _ in entry.objects]

	expected = run(rows)
	assert expected == [id(first), id(second)]
	empty = []
	through_empty = [(second, []), (empty, [("child", second)]), (first, empty)]
	chain = run(through_empty)
	assert chain == [id(first), id(empty), id(second)]
	calls = []
	run(rows, lambda: calls.append(1))
	with ExitStack() as cleanup:
		purge.install(api, cleanup, engine, None)
		assert run(rows) == expected
		assert run(through_empty) == chain
		assert run([(0, []), (root["history"][0], [])]) == [id(0), id(root["history"][0])]
		actual = []
		assert run(rows, lambda: actual.append(1)) == expected
		assert actual == calls
		seen = {}
		engine.reached(root, seen, None)
		assert id(0) in seen and id(root["history"][0]) in seen


def check_snapshot():
	revert = SimpleNamespace(RevertableDict=Mapping, RevertableList=Sequence, RevertableSet=Group)
	module = types.ModuleType("renpy.rollback")
	module.SlottedNoRollback = Ignored
	api = SimpleNamespace(revertable=revert, object=SimpleNamespace(Object=State))

	def trace(graph, root):
		audit = [False]
		records = [id(item) for item in graph(api, (root,), audit)]
		return records, audit

	previous = sys.modules.get("renpy.rollback")
	sys.modules["renpy.rollback"] = module
	try:
		from ap_npc.bridge.library import open_library

		dll, _ = open_library(GAME / "modifications/academy_performance_mod")

		def native(api, values, audit):
			return snapshot.graph(api, values, audit, children=dll.history_children)

		pages = {}
		records = SimpleNamespace(
			_pages=pages,
			_page=lambda value: pages.get(id(value)),
			_contains=dict.__contains__,
			_child_values_view=dict.values,
			_iter=dict.__iter__,
			_getitem=dict.__getitem__,
			_originals={"__contains__": dict.__contains__, "values": dict.values},
			child_values=lambda value: pages.get(id(value), value.values()),
		)
		batch = snapshot.build(records, dll.history_children, dll.history_scan)
		assert snapshot.containers.standard_views(records, Mapping, Sequence)
		kinds = snapshot.containers.scan_types(Mapping, Sequence)

		# Владелец вложенных контейнеров может жить только в стеке. При
		# остановке остаются все соседи, но ни один потомок самой анкеты.
		first = Mapping(id_npc=1, gender_npc=1)
		second = Mapping(id_npc=2, gender_npc=2)
		last = Mapping(id_npc=3, gender_npc=1, child=first)
		pending = [first, [{"next": second, "tail": [last]}], (), 0]
		seen = set()
		assert dll.history_scan(pending, seen, pages, kinds, "id_npc") == 1
		assert list(map(id, pending)) == list(map(id, (first, second, last)))
		assert len(seen) == 4 and id(last) not in seen
		assert dll.history_scan(pending, seen, pages, kinds, "id_npc") == 0
		assert list(map(id, pending)) == list(map(id, (first, second, last)))

		# Частично прочитанный словарь с нестандартным ключом остаётся целым.
		mixed = {"left": first, ("right", 1): second}
		pending = [Sequence([first, mixed])]
		assert dll.history_scan(pending, set(), pages, kinds, "id_npc") == 0
		assert list(map(id, pending)) == [id(first), id(mixed)]

		root = fixture()
		pairs = [("name", "a"), ("active", True), ("count", 0), ("empty", None)]
		pairs.extend([("record", root), (root, 1), ("flags", pairs)])
		long_list = pairs * 20
		long_list.append(long_list)
		long_dict = {str(i): item for i, item in enumerate(long_list)}
		shared = Mapping(id_npc=19, gender_npc=2)
		branch = ("nested", shared)
		other = Mapping(id_npc=18, gender_npc=1)
		history = [branch, ("other", other), branch, ("empty", None)] * 10
		shared["cycle"] = history
		for value in (
			Sequence([[], (), Sequence(), shared]),
			{"first": shared, ("custom", 1): other, "last": branch},
			Mapping(first=shared, second=other, id_npc=20, gender_npc=1),
			history,
			long_list,
			long_dict,
			pairs,
			root,
			[root],
			{"npc": root},
			Sequence([root, {1, 2}]),
		):
			expected = trace(stock._snapshot_graph, value)
			assert expected == trace(snapshot.graph, value)
			assert expected == trace(native, value)
			assert expected == trace(batch, value)

		# Владелец страницы может скрывать дочернюю запись от dict.values.
		child = Mapping(id_npc=2, gender_npc=1)
		page = Mapping()
		pages[id(page)] = [child]
		assert trace(batch, Sequence([page])) == ([id(child)], [False])

		# Содержимое записи читается после yield. Ранее посещённые объекты
		# не должны попасть в результат при повторной ссылке или цикле.
		parent = Mapping(id_npc=1, gender_npc=1)
		iterator = batch(api, ([parent, parent],))
		assert next(iterator) is parent
		parent["nested"] = Sequence([parent, page])
		assert next(iterator) is child
		assert list(iterator) == []

		class Key:
			def __hash__(self):
				return hash("id_npc")

			def __eq__(self, other):
				calls.append(other)
				return False

		calls = []
		custom = {Key(): child}
		# При коллизии один поиск CPython может повторно сравнить тот же ключ.
		expected = trace(stock._snapshot_graph, custom)
		comparisons = calls.copy()
		calls.clear()
		assert trace(batch, custom) == expected == ([id(child)], [True])
		assert comparisons and calls == comparisons
	finally:
		if previous is None:
			del sys.modules["renpy.rollback"]
		else:
			sys.modules["renpy.rollback"] = previous


def check_page_order():
	"""Общие схемы не должны объединять значения или скрывать перестановку полей."""
	from contextlib import ExitStack
	import academy_npc_records as records
	from ap_npc.hooks import replace
	from ap_npc.hooks.page_order import PageOrder

	class Record(dict):
		__iter__ = records._iter
		__getitem__ = records._getitem

	api = SimpleNamespace(revertable=SimpleNamespace(RevertableDict=Record))
	with ExitStack() as cleanup:
		replace(cleanup, records, "_api", api)
		replace(cleanup, records, "_child_values_view", Record.values)
		replace(cleanup, records, "_pages", {})
		cache = PageOrder(records)

		def attach(value, order):
			page = records._Page(value, b"", order, ("cold",))
			records._pages[id(value)] = page
			return page

		order = ("first", "cold", "second")
		left = Record(first=[], second=[])
		right = Record(first=[], second=[])
		assert not cache.matches(left)
		page = attach(left, order)
		assert attach(right, order).order is page.order
		assert cache.matches(left) and cache.matches(right)
		right["first"] = left
		assert cache.matches(right)
		assert next(records.child_values(right)) is left

		# Новое поле следует за известными. Удаление и вставка меняют
		# физический порядок, даже если итоговое число полей осталось тем же.
		right["extra"] = right
		assert cache.matches(right)
		right["first"] = right.pop("first")
		assert not cache.matches(right)
		assert next(records.child_values(right)) is left
		assert cache.matches(left)
		left["cold"] = []
		assert not cache.matches(left)

		class Custom(str):
			pass

		odd = Record({Custom("first"): []})
		attach(odd, order)
		assert not cache.matches(odd)
		attach(left, (Custom("foreign"), "second"))
		assert not cache.matches(left)
		valid = Record(first=[])
		attach(valid, order)
		assert cache.matches(valid)
		replace(cleanup, records, "child_values", lambda value: ())
		assert not cache.matches(valid)


def check_page_sizes():
	import academy_npc_records as records
	from ap_npc.hooks.page_bytes import PageBytes, _page_size

	class Text(str):
		pass

	for fields, scalar in (
		({}, True),
		({"ключ": "😀", "": 2 ** 129, "x": False, "y": -3.25, "z": None}, True),
		({"x": Text("test")}, False),
		({Text("key"): "test"}, False),
		({"extra": []}, False),
		({1: None}, False),
	):
		size = sys.getsizeof(fields) + sum(
			sys.getsizeof(k) + sys.getsizeof(v) for k, v in fields.items()
		)
		assert _page_size(fields) == (size, scalar)

	cache = PageBytes(lambda message: None, records)
	limit = records._MAX_BYTES
	try:
		for fields in ({"x": "тест", "y": 2}, {"x": [1], "y": 2}):
			blob = cache.compress(pickle.dumps(fields, protocol=4), 1)
			page = SimpleNamespace(blob=blob, order=("y", "x", "z"), deleted={"y", "z"})
			for records._MAX_BYTES in (1, limit):
				records.trim()
				expected = records._materialize({"y": 0, "new": None}, page)
				size = records._decoded_bytes
				records.trim()
				actual = cache.materialize(records, {"y": 0, "new": None}, page)
				assert list(actual.items()) == list(expected.items())
				assert records._decoded_bytes == size
				assert (blob in cache._sizes) == (size > 0 and type(fields["x"]) is str)
	finally:
		records._MAX_BYTES = limit
		records.trim()


def check_page_bytes():
	import pickle
	import zlib
	from contextlib import ExitStack

	import academy_npc_records as records
	from ap_npc.hooks import page_bytes

	callbacks = []
	api = SimpleNamespace(
		write_log=lambda message: None,
		config=SimpleNamespace(after_load_callbacks=callbacks),
	)
	raw = pickle.dumps({"field": "тест", "number": 0, "missing": None}, protocol=4)
	with ExitStack() as cleanup:
		page_bytes.install(api, cleanup, records)
		cache = records.zlib
		assert cache is not zlib
		blob = cache.compress(raw, 1)
		assert blob == zlib.compress(raw, 1)
		assert cache.decompress(blob) is raw
		assert cache.decompress(blob, 15) == raw
		assert cache.crc32(raw) == zlib.crc32(raw)
		cost = len(raw) + len(blob)
		assert cache.compress(bytes(bytearray(raw)), 1) is blob and cache._size == cost
		assert cache.compress(raw, 9) == zlib.compress(raw, 9)
		assert cache.compress(raw, level=1) == blob
		assert cache._compressed == {raw: blob}

		# Внутренний LRU игры определяет, когда создаётся новый словарь.
		records.trim()
		first = records._base(blob)
		assert records._base(blob) is first
		size = records._decoded_bytes
		records.trim()
		second = records._base(blob)
		assert first == second and first is not second
		assert records._decoded_bytes == size
		records.trim()

		page = SimpleNamespace(blob=blob, order=tuple(first), deleted=frozenset())
		assert cache.materialize(records, {}, page) == first
		assert cache._sizes[blob] == size
		previous = records._decoded[blob][0]
		records.trim()
		page.deleted = frozenset(("missing",))
		fields = cache.materialize(records, {"number": False}, page)
		assert list(fields) == ["field", "number"] and fields["number"] is False
		assert records._decoded[blob][0] is not previous and records._decoded_bytes == size
		records.trim()
		limit = records._MAX_PAGES
		try:
			records._MAX_PAGES = 1
			other_blob = zlib.compress(pickle.dumps({"other": 1}, protocol=4), 1)
			records._base(other_blob)
			cache.materialize(records, {}, page)
			assert list(records._decoded) == [blob] and records._decoded_bytes == size
		finally:
			records._MAX_PAGES = limit
			records.trim()

		other = bytearray(b"mutable")
		mutable = cache.compress(other, 1)
		other.clear()
		assert mutable not in cache._entries and cache.decompress(mutable) == b"mutable"
		thread = threading.Thread(target=cache.compress, args=(b"worker", 1))
		thread.start()
		thread.join()
		assert cache._size == cost
		oversized = bytes(page_bytes._MAX_BYTES + 1)
		assert cache.compress(oversized, 1) not in cache._entries
		assert cache._size == cost

		for index in range(page_bytes._MAX_ENTRIES):
			cache.compress(index.to_bytes(4, "little"), 1)
		assert len(cache._entries) == page_bytes._MAX_ENTRIES and blob not in cache._entries
		assert raw not in cache._compressed
		assert blob not in cache._sizes
		assert cache.decompress(blob) == raw
		for index in range(5):
			cache.compress(bytes([index]) * (page_bytes._MAX_BYTES // 3), 1)
		assert len(cache._entries) == 2 and cache._size <= page_bytes._MAX_BYTES
		assert cache._compressed == {value: key for key, value in cache._entries.items()}
		callbacks[0]()
		assert cache._size == 0 and not cache._entries and not cache._sizes
		assert not cache._compressed
		try:
			cache.decompress(b"invalid")
		except zlib.error:
			pass
		else:
			raise AssertionError("Ошибка повреждённой страницы не передана игре")

	assert records.zlib is zlib and not callbacks


def check_archive():
	api = SimpleNamespace(version_string="8.4.1", write_log=print)
	event = SimpleNamespace(pump=lambda: None)
	api.display = SimpleNamespace(core=SimpleNamespace(pygame=SimpleNamespace(event=event)))
	record = stock.FastSaveRecord(api, b"image", "тест", "{}", b"a" * archive._MIN_LOG_BYTES)
	original = stock.FastSaveRecord._write_archive
	threads = []

	def compress(data, stream, level, signatures):
		threads.append(threading.current_thread())
		original(data, stream, level, signatures)

	def contents(write):
		output = io.BytesIO()
		write(record, output, 1, "test")
		with zipfile.ZipFile(output) as result:
			return [(name, result.read(name)) for name in result.namelist()]

	write = archive.build(api, compress)
	assert contents(write) == contents(original)
	assert threads[0] is not threading.main_thread()
	record.log = b"small"
	assert contents(write) == contents(original)
	assert threads[-1] is threading.main_thread()

	def fail(*args):
		raise OSError("test")

	record.log = b"a" * archive._MIN_LOG_BYTES
	try:
		contents(archive.build(api, fail))
	except OSError as error:
		assert str(error) == "test"
	else:
		raise AssertionError("compression error lost")


def check_text():
	class Gender:
		gender = "female"

		def format(self, text, name):
			return text.format(name=name, pronoun=self.gender)

	def story(owner, text, name):
		return render(owner, text, name)

	store = SimpleNamespace(GenderText=Gender, _preferences=SimpleNamespace(language=None))
	cache = {}
	render = generation._formatter(store, story.__code__, Gender.format, cache)
	owner = Gender()
	for gender in ("female", "male"):
		owner.gender = gender
		for name in ("Тест", "{name}", "{}", ""):
			for text in (
				"{name}{name}",
				"{pronoun}",
				"{{name}}",
				"{name!r:12}",
				"{name} {pronoun}",
			):
				assert story(owner, text, name) == owner.format(text, name)


class HistoryEntry:
	def __getstate__(self):
		return vars(self).copy()


class SnapshotMapping(dict):
	"""Повторяет замену итератора у физического словаря Ren'Py."""

	def __iter__(self):
		return dict.__iter__(self)

	def __getitem__(self, key):
		raise AssertionError("Unexpected logical lookup in a physical record")


def check_physical_copy():
	from ap_npc.bridge.library import open_library
	from ap_npc.hooks import frozen

	dll, _ = open_library(GAME / "modifications/academy_performance_mod")
	api = SimpleNamespace(revertable=SimpleNamespace(
		RevertableDict=SnapshotMapping, RevertableList=Sequence,
	))
	records = SimpleNamespace(_page=lambda value: None)
	shared = [1]
	simple = SnapshotMapping(number=0, empty=None, child=shared)
	simple["self"] = simple
	key = (4, 5, 6)
	mixed = SnapshotMapping(first=False)
	mixed[key] = shared
	graph = frozen.capture((simple, mixed, key), api, records, dll.history_freeze)
	assert graph is not None
	shared.append(2)
	first, second, old_key = pickle.loads(pickle.dumps(graph, 5))
	assert type(first) is type(second) is SnapshotMapping
	assert list(first) == list(simple) and list(second) == list(mixed)
	assert first.get("self") is first and first.get("child") == [1]
	assert first.get("child") is second.get(old_key)
	assert list(second)[1] is old_key

	# Нестандартный ключ в середине вложенной записи отменяет только её
	# отложенные поля. Остальные дочерние объекты сохраняют порядок и связи.
	nested = SnapshotMapping(before=shared)
	nested[key] = simple
	root = {"nested": nested, "after": shared, "empty": [], "again": simple}
	wide = {str(i): [root, i] for i in range(512)}
	root["wide"] = wide
	graph = frozen.capture(root, api, records, dll.history_freeze)
	assert graph is not None
	wide.clear()
	nested.clear()
	shared.clear()
	root.clear()
	old = pickle.loads(pickle.dumps(graph, 5))
	assert list(old) == ["nested", "after", "empty", "again", "wide"]
	assert old["nested"].get(key) is old["again"]
	assert old["nested"].get("before") is old["after"] is old["again"].get("child")
	assert old["after"] == [1, 2] and old["empty"] == []
	assert len(old["wide"]) == 512
	assert all(row[0] is old and str(row[1]) == name for name, row in old["wide"].items())


def check_page_copy():
	"""Скрытые поля, атрибуты и общая ссылка страницы переживают смену мира."""
	from ap_npc.bridge.library import open_library
	from ap_npc.hooks import frozen

	dll, _ = open_library(GAME / "modifications/academy_performance_mod")
	api = SimpleNamespace(revertable=SimpleNamespace(
		RevertableDict=Mapping, RevertableList=Sequence,
	))
	for key in ("item", ("page", 1, 2)):
		child = Sequence([0])
		source = Mapping(live=child)
		source.extra = child
		page = {key: None, "flag": False}
		records = SimpleNamespace(
			_page=lambda value: page if value is source else None,
			_materialize=lambda value, fields: dict(fields, **value),
		)
		graph = frozen.capture((source, child), api, records, dll.history_freeze)
		assert graph is not None
		source.clear()
		page.clear()
		child.append(1)
		encoded = frozen._encode(graph)
		assert encoded == pickle.dumps(graph, protocol=5)
		result, shared = pickle.loads(encoded)
		assert type(result) is Mapping and list(result) == [key, "flag", "live"]
		assert result[key] is None and result["flag"] is False
		assert result["live"] is result.extra is shared and shared == [0]


def check_blocking_flush():
	"""Только основной поток без обратного вызова отменяет паузы записи."""
	from concurrent.futures import ThreadPoolExecutor
	from contextlib import ExitStack
	from ap_npc.hooks import frozen, replace

	sleeps = []
	stream = frozen._Stream()

	def original(callback=None, report_errors=True, retry_errors=True):
		if callback is not None:
			callback()
		if threading.current_thread() is threading.main_thread():
			pool.submit(stream.write, b"a").result()
		else:
			stream.write(b"b")
		if not retry_errors:
			assert not report_errors
			raise OSError("test")
		return frozen._waiting_for_saves

	with ExitStack() as cleanup, ThreadPoolExecutor(max_workers=1) as pool:
		replace(cleanup, frozen, "time", SimpleNamespace(sleep=sleeps.append))
		flush = frozen._blocking_flush(original, lambda message: None)
		assert flush() and not sleeps
		assert not flush(yield_callback=lambda: stream.write(b"c"))
		assert not pool.submit(flush).result()
		assert sleeps == [0.001] * 3
		try:
			flush(None, False, retry_errors=False)
			raise AssertionError("Missing flush error")
		except OSError:
			pass
		assert not frozen._waiting_for_saves
		assert stream.getvalue() == b"acaba"
		assert stream.write(b"x") == 1 and len(sleeps) == 4


def check_frozen():
	"""Снимок отделён от мира до запуска очереди, даже при циклах и повторе."""
	from concurrent.futures import ThreadPoolExecutor
	from ap_npc.bridge.library import open_library
	from ap_npc.hooks import frozen

	entries = [SimpleNamespace(objects=[None] * 5500) for _ in range(2)]
	log = SimpleNamespace(log=entries)
	assert frozen._large_history(log)
	entries[0].objects.pop()
	assert not frozen._large_history(log)
	entries.append(SimpleNamespace(objects=(None,)))
	assert not frozen._large_history(log)

	# Небольшой журнал с длинными состояниями тоже дорог для Pickler.
	state = [("field", 1)] * 100
	log.log = [
		SimpleNamespace(objects=[(object(), state.copy()) for _ in range(1500)])
		for _ in range(2)
	]
	assert frozen._large_history(log)
	log.log[0].objects.pop()
	log.log[0].objects.append(log.log[1].objects[0])
	assert not frozen._large_history(log)
	log.log[0].objects.append((None, tuple(state)))
	assert not frozen._large_history(log)
	log.log[0].objects.append((None, state))
	log.log.append(SimpleNamespace(objects=None))
	assert not frozen._large_history(log)

	dll, _ = open_library(GAME / "modifications/academy_performance_mod")
	api = SimpleNamespace(
		revertable=SimpleNamespace(RevertableDict=Mapping, RevertableList=Sequence),
		write_log=lambda message: None,
	)
	records = SimpleNamespace(_page=lambda value: None)
	npc = Mapping(name="before", missing=None, empty=Sequence(), number=0)
	npc["same"] = npc["empty"]
	npc["different"] = Sequence()
	history = Sequence([npc, npc])
	npc["history"] = history
	cycle = (history,)
	history.append(cycle)
	entry = HistoryEntry()
	entry.objects = [(npc, [("history", history)])]
	# Обработчик сцены ссылается на тот же объект, которому принадлежит.
	entry.callback = entry.__getstate__
	entry.alias = entry.callback
	key = (1, 2, 3)
	data = ({key: entry}, cycle, key, npc)
	graph = frozen.capture(data, api, records, dll.history_freeze)
	assert graph is not None
	npc["name"] = "after"
	npc["empty"].append("after")
	history.clear()
	entry.objects.clear()

	writes = []

	def write(filename):
		assert threading.current_thread() is not threading.main_thread()
		writes.append(record.log)
		if len(writes) == 1:
			raise OSError("retry")

	record = SimpleNamespace(log=b"", write_file=write)
	task = frozen.PendingRecord(record, graph)
	with ThreadPoolExecutor(max_workers=1) as pool:
		assert isinstance(pool.submit(task.write_file, "test").exception(), OSError)
		pool.submit(task.write_file, "test").result()
	assert writes[0] is writes[1] and task.graph is None
	assert record.log == pickle.dumps(graph, protocol=5)
	assert b"ap_npc" not in record.log
	root, loop, old_key, old = pickle.loads(record.log)
	assert next(iter(root)) is old_key
	assert old["name"] == "before" and old["missing"] is None
	assert type(old) is Mapping and type(old["empty"]) is Sequence
	assert old["same"] is old["empty"] and old["different"] is not old["empty"]
	old["different"].append(1)
	assert not old["empty"]
	assert old["number"] == 0 and not old["empty"]
	assert old["history"] is loop[0] and loop[0][2] is loop
	assert loop[0][0] is loop[0][1] is old
	assert root[key].objects[0][1][0][1] is loop[0]
	assert root[key].callback is root[key].alias
	assert root[key].callback.__self__ is root[key]
	assert root[key].callback()["objects"][0][0] is old


def check_history_columns():
	"""Проверяет чтение штатным pickle, общие ссылки и исключение циклов."""
	from ap_npc.bridge.library import open_library
	from ap_npc.hooks import history_columns, serialization

	dll, _ = open_library(GAME / "modifications/academy_performance_mod")
	table = {}
	history_columns.register(table, HistoryEntry, HistoryEntry, dll.history_columns)
	shared = Mapping(field=None)
	orders = {}
	keys = ["field_" + str(i) for i in range(40)]
	assert history_columns._order(keys, orders) is keys
	assert history_columns._order(keys.copy(), orders) is keys
	distinct = [key.encode().decode() for key in keys]
	assert distinct == keys and distinct[0] is not keys[0]
	assert history_columns._order(distinct, orders) is distinct

	def fields():
		return [(str(i), shared if i % 2 else False) for i in range(120)]

	entry = HistoryEntry()
	entry.objects = [(shared, fields()) for _ in range(6)]
	row = entry.objects[1]
	state = entry.objects[2][1]
	pair = entry.objects[3][1][42]
	entry.objects[4][1].append(("cycle", entry.objects[4][1]))
	packed = table[HistoryEntry](entry)[2]["objects"]
	assert packed is not entry.objects
	assert packed[1] is row and packed[2][1] is state and packed[3][1][42] is pair
	assert packed[4] is entry.objects[4]
	assert all(type(packed[i][1]) is history_columns._Pairs for i in (0, 5))
	del packed
	alias = entry.objects
	assert table[HistoryEntry](entry)[2]["objects"] is alias
	del alias

	source = (entry, shared, row, state, pair)
	plain = pickle.dumps(source, protocol=5)
	output = io.BytesIO()
	serialization.dump(source, output, table)
	assert output.getvalue() != plain and b"history_columns" not in output.getvalue()
	loaded = pickle.loads(output.getvalue())
	rows = loaded[0].objects
	assert rows[0][1][1][1] is loaded[1]
	assert rows[1] is loaded[2] and rows[2][1] is loaded[3] and rows[3][1][42] is loaded[4]
	assert rows[4][1][-1][1] is rows[4][1]
	# При чтении CPython объединяет некоторые односимвольные строки.
	assert pickle.dumps(loaded, protocol=5) == pickle.dumps(pickle.loads(plain), protocol=5)
	assert pickle.dumps(source, protocol=5) == plain


def check_history_fields():
	"""Сверяет отложенный разбор с игрой, включая смену списка после чтения."""
	from ap_npc.bridge.library import open_library
	from ap_npc.hooks.history_candidates import HistoryFields, _read_fields

	dll, _ = open_library(GAME / "modifications/academy_performance_mod")
	inspect = HistoryFields(dll.history_fields)
	log = object()
	inspect.begin(log)
	shared = Mapping()
	rows = [(str(i), i) for i in range(32)]
	rows.extend([("a", shared), ("b", shared), ("a", None), ("0", False)])
	expected = stock._snapshot_state(rows)
	first = _read_fields(rows, stock, inspect)
	frozen = first.pairs
	assert type(frozen) is tuple
	rows[-1] = ("0", shared)
	inspect.begin(log)
	second = _read_fields(rows, stock, inspect)
	assert first.presence() is second.presence()
	assert all(value is None for value in second.presence().values())
	assert dict(second.pairs)["0"] is shared
	rows.reverse()
	reordered = _read_fields(rows, stock, inspect)
	assert reordered.schema is not second.schema
	assert list(dict(reordered.pairs).items()) == list(stock._snapshot_state(rows).items())
	rows[-1] = ("preferences", None)
	assert "preferences" in _read_fields(rows, stock, inspect).presence()
	rows[-1] = ("id_npc", 1)
	assert _read_fields(rows, stock, inspect) == stock._snapshot_state(rows)
	inspect.begin(object())
	assert not inspect.schemas and not inspect.previous
	inspect.remaining = 0
	assert _read_fields(list(frozen), stock, inspect) == frozen
	assert not inspect.schemas
	rows.clear()
	shared["new"] = 1
	actual = dict(frozen)
	assert list(expected.items()) == list(actual.items())
	assert actual["b"] is shared and actual["a"] is None and actual["0"] is False
	assert _read_fields([], stock, inspect) == ()

	class Key(str):
		pass

	assert dll.history_string_keys(Mapping(), str) == 1
	assert dll.history_string_keys(Mapping(a=0, b=None), str) == 1
	assert dll.history_string_keys(Mapping({Key("x"): 0}), str) == 0
	assert dll.history_string_keys({"a": 0, 1: True}, str) == 0

	for item in (("id_npc", 1), (Key("x"), 1), (1, 0), ("x",), ["x", None], None):
		state = [*frozen, item]
		assert dll.history_fields(tuple(state), "id_npc", ()) == 0
		assert _read_fields(state, stock, inspect) == stock._snapshot_state(state)


def check_history():
	shared = Mapping(layer=Sequence([0, False, None]))
	source = Mapping(left=shared, right=shared, name="тест", missing=None)
	defaults = history._appearance_defaults(source.items())
	assert defaults == copy.deepcopy(source)
	assert defaults["left"] is defaults["right"] and defaults["left"] is not shared

	def restore_case(indexed):
		first, second, removed = Mapping(), Mapping(), Mapping()
		entry = SimpleNamespace(objects=[(second, 3), (first, 4), (second, 5)])
		states = [(entry, 0, (first, 1)), (entry, 1, (second, 2)), (entry, 2, (removed, 0))]
		snap = SimpleNamespace(states=states, mutations=[], restored={})
		restore = stock._PortableNpcSnapshot.restore
		if indexed:
			restore = history._indexed_restore(restore)
		restore(snap)
		assert snap.states is states
		return [value for obj, value in entry.objects]

	assert restore_case(False) == restore_case(True) == [2, 1, 5]


def check_record_fields():
	"""Сверяет значения, порядок, общие ссылки и замену схемы в журнале."""
	from ap_npc.bridge.library import open_library
	from ap_npc.hooks.history_candidates import HistoryFields, RecordFields, _read_fields
	from ap_npc.hooks import history_check

	dll, _ = open_library(GAME / "modifications/academy_performance_mod")
	reader = HistoryFields(dll.history_fields)
	log = object()
	reader.begin(log)
	appearance = {"strands_the_front": 0, "preferences": [], "type_body_in_male": None}
	rows = [(str(index), index) for index in range(32)]
	rows.extend([
		("id_npc", 1), ("gender_npc", 2), ("appearance", None),
		("id_npc", 7), ("gender_npc", 1), ("appearance", appearance), ("other", appearance),
	])
	initial = stock._snapshot_state(rows)
	first = _read_fields(rows, stock, reader)
	assert type(first) is RecordFields and first.expanded is None
	assert first["id_npc"] == 7 and first["gender_npc"] == 1
	assert not history_check.needs_restore(first)
	reader.begin(log)
	rows[-2] = ("appearance", {})
	second = _read_fields(rows, stock, reader)
	assert history_check.needs_restore(second)
	assert first.full() is first.full() and type(first.full()) is dict
	assert list(first.full().items()) == list(initial.items())
	assert first.full()["other"] is first.full()["appearance"] is appearance
	assert list(second.full().items()) == list(dict(rows).items())
	rows.reverse()
	reversed_fields = _read_fields(rows, stock, reader)
	assert reversed_fields["id_npc"] == 1 and reversed_fields["appearance"] is None
	assert list(reversed_fields.full().items()) == list(dict(rows).items())
	for name in ("i", ""):
		rows[-1] = (name, True)
		assert _read_fields(rows, stock, reader) == stock._snapshot_state(rows)
	for missing in ("gender_npc", "appearance"):
		partial = [pair for pair in rows if pair[0] not in (missing, "")]
		assert _read_fields(partial, stock, reader) == stock._snapshot_state(partial)
	reader.begin(object())
	assert not reader.by_size and not reader.previous


def check_record_recovery():
	"""Сравнивает дополнение неполной анкеты и восстановление после ошибки записи."""
	from contextlib import ExitStack
	import academy_npc_records as records
	from ap_npc.bridge.library import open_library
	from ap_npc.hooks import history_check, replace

	dll, _ = open_library(GAME / "modifications/academy_performance_mod")

	def run(optimized):
		body = Mapping(preferences=[])
		root = Mapping(id_npc=1, gender_npc=1, appearance=body)
		pairs = [(str(i), i) for i in range(32)] + list(root.items())
		entry = SimpleNamespace(stores={}, objects=[(root, pairs)])
		log = SimpleNamespace(log=[entry], current=entry, complete=lambda flag: None, mutated={})
		api = SimpleNamespace(
			game=SimpleNamespace(log=log),
			revertable=SimpleNamespace(RevertableDict=Mapping, RevertableList=Sequence),
			store=SimpleNamespace(
				_npc_store_items=lambda: [],
				_npc_needs_restore=history_check.needs_restore,
			),
			write_log=print,
		)

		def source(instance, value):
			assert type(value) is dict and value["31"] == 31
			return dict(value, appearance=dict(body, strands_the_front=0, type_body_in_male=None))

		with ExitStack() as cleanup:
			replace(cleanup, stock, "_legacy_graph_dirty", False)
			replace(cleanup, stock, "_legacy_graph_unsafe", False)
			replace(cleanup, stock, "_legacy_graph_records", [])
			replace(cleanup, stock, "_prune_derived_history", lambda api: None)
			replace(cleanup, stock, "_store_roots", lambda api: {})
			replace(cleanup, stock._PortableNpcSnapshot, "source", source)
			if optimized:
				replace(cleanup, history_check, "select", lambda original, *_: original)
				history.install(api, cleanup, stock, records, dll.history_fields)
			try:
				with stock._portable_npc_snapshot(api):
					state = entry.objects[0][1]
					assert state is not pairs and dict(state)["appearance"] is body
					assert "type_body_in_male" in body
					result = list(dict(state)), list(body.items())
					raise OSError("test")
			except OSError as error:
				assert str(error) == "test"
			assert entry.objects[0][1] is pairs and body == {"preferences": []}
			return result

	assert run(False) == run(True)


def check_empty_state():
	"""Пустое хранилище списка не исключает логические пары у чужого типа."""
	from ap_npc.hooks.history_candidates import empty_state, state_sequence

	api = SimpleNamespace(revertable=SimpleNamespace(RevertableList=Sequence))
	assert state_sequence(api) is Sequence
	assert empty_state([], None)
	assert empty_state(Sequence(), Sequence)
	assert not empty_state(Sequence([("id_npc", 1)]), Sequence)
	assert not empty_state(Sequence(), None)
	with_keys = Sequence()
	with_keys.keys = lambda: ()
	assert not empty_state(with_keys, Sequence)

	class Pairs(Sequence):
		def __iter__(self):
			yield "id_npc", 1

	class Keys(Sequence):
		def keys(self):
			return ("id_npc",)

		def __getitem__(self, key):
			return 1

	for kind in (Pairs, Keys):
		value = kind()
		api.revertable.RevertableList = kind
		assert not empty_state(value, state_sequence(api))
		assert stock._snapshot_state(value) == {"id_npc": 1}


def check_deferred_history():
	"""Поздняя анкета даёт источник ранее встреченной внешности."""
	import weakref
	from ap_npc.hooks import history_check, history_updates

	child = Mapping()
	parent = Mapping(id_npc=1, gender_npc=1, appearance=child)
	old = list(parent.items())
	empty = []
	entry = SimpleNamespace(objects=[(child, empty), (parent, old)])
	mutation = weakref.ref(child), []
	log = SimpleNamespace(mutated={id(child): mutation})
	api = SimpleNamespace(
		game=SimpleNamespace(log=log),
		store=SimpleNamespace(_npc_needs_restore=history_check.needs_restore),
	)
	fields = {"strands_the_front": None, "preferences": [], "type_body_in_male": 0}
	source = dict(parent, appearance=fields)
	for check in (None, history_check.needs_restore):
		instance = stock._PortableNpcSnapshot(api)
		instance.source = lambda value: source
		instance.sparse_root_states.add(id(old))
		instance.defaults[id(parent)] = parent, source, True
		states = [
			(entry, 0, child, empty, ()),
			(entry, 1, parent, old, dict(old)),
		]
		try:
			history_updates.apply(instance, stock, states, check)
			assert entry.objects[0][1] == list(fields.items())
			assert log.mutated[id(child)][1] == list(fields.items())
			assert dict(entry.objects[0][1])["preferences"] is fields["preferences"]
		finally:
			instance.restore()
		assert entry.objects[0][1] is empty and entry.objects[1][1] is old
		assert log.mutated[id(child)] is mutation and not child

	from ap_npc.bridge.library import open_library
	from ap_npc.hooks.history_candidates import HistoryFields, _read_fields

	dll, _ = open_library(GAME / "modifications/academy_performance_mod")
	reader = HistoryFields(dll.history_fields)
	empty.extend((str(index), index) for index in range(32))
	empty.append(("preferences", None))
	for value in (None, False, [], child):
		reader.begin(log)
		empty[-1] = ("preferences", value)
		instance = stock._PortableNpcSnapshot(api)
		instance.defaults[id(child)] = child, fields, False
		instance.appearance_genders[id(child)] = 1
		row = entry, 0, child, empty, _read_fields(empty, stock, reader)
		try:
			history_updates.apply(instance, stock, [row], history_check.needs_restore)
			result = dict(entry.objects[0][1])
			assert result["preferences"] is value
			assert result["type_body_in_male"] == 0
			assert list(result)[:32] == list(map(str, range(32)))
		finally:
			instance.restore()
		assert entry.objects[0][1] is empty


def check_empty_history():
	"""Заполнение не перезаписывает существующие поля и не объединяет состояния."""
	fallbacks = []

	def original(*args):
		fallbacks.append(True)
		return stock._PortableNpcSnapshot.fill(*args)

	fill = history._expand_pages(original, None, Mapping)
	shared = Mapping()
	source = {"first": shared, "missing": None, "alias": shared, "i": 0}
	snapshot = SimpleNamespace(defaults={}, restored={})
	first = {}
	second = {}
	fill(snapshot, first, source, remember=False)
	fill(snapshot, second, source, remember=False)
	assert not fallbacks
	assert list(first.items()) == list(source.items()) == list(second.items())
	assert first["alias"] is second["first"] is shared
	assert first is not second
	assert not snapshot.defaults and not snapshot.restored

	for fields, defaults, root, seen in (
		({"first": False}, source, False, None),
		({}, {1: "int"}, False, None),
		({}, Mapping(source), False, None),
		({}, source, True, None),
		({}, source, False, set()),
	):
		expected = fields.copy()
		stock._PortableNpcSnapshot.fill(snapshot, expected, defaults, root, False, seen)
		fill(snapshot, fields, defaults, root, False, seen)
		assert list(fields.items()) == list(expected.items())
		assert fallbacks.pop()


def check_page_restore():
	appearance = Mapping(warm="live")
	page = object()
	pages = {id(appearance): page}
	records = SimpleNamespace(
		_pages=pages,
		_page=lambda value: pages.get(id(value)),
		snapshot_items=lambda value: (("cold", 0), ("warm", "live")),
	)
	snap = SimpleNamespace(
		mutations=[],
		states=[],
		restored={},
		defaults={},
		pages=records,
		appearance_genders={},
	)
	fill = history._expand_pages(stock._PortableNpcSnapshot.fill, records, Mapping)
	fill(snap, appearance, {"warm": "default", "missing": False})
	assert appearance == {"warm": "live", "cold": 0, "missing": False}
	assert id(appearance) not in pages
	stock._PortableNpcSnapshot.restore(snap)
	assert appearance == {"warm": "live"} and pages[id(appearance)] is page


def check_flat_fields():
	from contextlib import ExitStack
	from ap_npc.hooks import history_fields

	records = SimpleNamespace(
		_page=lambda obj: None,
		_reduce=Mapping.__reduce_ex__,
		_update=Mapping.update,
		_set=Mapping.__setitem__,
		_snapshot_items_view=Mapping.items,
		_child_values_view=Mapping.values,
		_iter=Mapping.__iter__,
		_getitem=Mapping.__getitem__,
	)
	runtime = SimpleNamespace(_watches={}, _appearance_watches={})
	empty = Sequence()
	items = {"left": empty, "right": empty, "other": Sequence(), "nested": [empty]}
	fields = history_fields.defaults(items.items(), Mapping, records, Sequence)
	assert type(fields["left"]) is Sequence and fields["left"] is not empty
	assert fields["left"] is fields["right"] is fields["nested"][0]
	assert fields["other"] is not fields["left"]
	empty.extra = [1]
	assert history_fields._empty_list(empty, Sequence) is None
	fields = history_fields.defaults(items.items(), Mapping, records, Sequence)
	assert fields["left"].extra == [1] and fields["left"].extra is not empty.extra
	del empty.extra
	empty.append(empty)
	assert history_fields._empty_list(empty, Sequence) is None
	fields = history_fields.defaults(items.items(), Mapping, records, Sequence)
	assert fields["left"][0] is fields["left"]
	source = Mapping((str(i), i) for i in range(102))
	source.update(empty=None, zero=0, flag=False)
	name = "academy_distribution_runtime"
	with ExitStack() as cleanup:
		if name in sys.modules:
			cleanup.callback(sys.modules.__setitem__, name, sys.modules[name])
		else:
			cleanup.callback(sys.modules.pop, name)
		sys.modules[name] = runtime
		flags = Mapping((str(i), bool(i % 2)) for i in range(102))
		copied = history_fields._flat_copy(flags, Mapping, records)
		assert list(copied.items()) == list(flags.items())
		assert all(type(item) is bool for item in copied.values())
		flags["0"] = True
		assert copied["0"] is False
		flags["101"] = []
		assert history_fields._flat_copy(flags, Mapping, records) is None
		del flags["101"]
		flags[("custom",)] = False
		assert history_fields._flat_copy(flags, Mapping, records) is None

		clone = history_fields._flat_copy(source, Mapping, records)
		assert type(clone) is Mapping and clone is not source
		assert list(clone.items()) == list(source.items())

		items = {"left": source, "right": source}
		result = history_fields.defaults(items.items(), Mapping, records)
		assert result["left"] is result["right"] and result["left"] is not source

		source["loop"] = source
		assert history_fields._flat_copy(source, Mapping, records) is None
		result = history_fields.defaults(items.items(), Mapping, records)
		assert result["left"]["loop"] is result["right"]
		del source["loop"]
		source.extra = []
		assert history_fields._flat_copy(source, Mapping, records) is None
		del source.extra
		source["id_npc"] = 1
		assert history_fields._flat_copy(source, Mapping, records) is None


def check_work_watches():
	"""Смена любого вложенного списка должна вернуть управление Python."""
	import weakref
	from ap_npc.bridge.library import open_library

	_, watched = open_library(GAME / "modifications/academy_performance_mod")
	actor = "npc1"
	mask = frozenset(("depravity",))
	keys = (
		"work_of_RNPCs", "npc_stats", "birthday", "appearance", None, mask,
		Mapping, Sequence, int, float, str, bool, type(None), bytes,
	)
	lines = Sequence(["one", "two"])
	shift = Mapping(lines=lines)
	schedule = Mapping(day=shift)
	work = Mapping(schedule=schedule)
	birthday = Sequence([1, 2])
	stats = Mapping(power=2)
	appearance = Mapping()
	npc = Mapping(work_of_RNPCs=work, birthday=birthday, npc_stats=stats, appearance=appearance)
	registry = {}
	pages = {}
	birthdays = {id(birthday)}
	for child in (work, schedule, shift, lines, birthday, stats, appearance):
		fields = mask if child is appearance else None
		registry[id(child)] = weakref.ref(child), {actor}, fields

	def ready():
		return watched(npc, actor, keys, registry, pages, birthdays)

	assert ready()
	shift["lines"] = Sequence(lines)
	assert not ready()
	shift["lines"] = lines
	pages[id(schedule)] = object()
	assert not ready()
	pages.clear()
	shift["cycle"] = work
	assert not ready()
	del shift["cycle"]
	registry[id(lines)][1].clear()
	assert not ready()
	registry[id(lines)][1].add(actor)
	assert ready()
	birthdays.clear()
	assert not ready()


def check_defaults():
	from contextlib import ExitStack
	from ap_npc.hooks import replace
	import weakref
	import academy_npc_records as records

	def run(optimized, dirty, sparse):
		shared = Sequence([0, False, None])
		body = Mapping(left=shared, right=shared, name="тест")
		npc = Mapping(id_npc=1, gender_npc=2, appearance=body)
		old = [("name", None)]
		row = body, old
		entry = SimpleNamespace(objects=[row], stores={"store": {"npc1": npc}})
		change = weakref.ref(body), old
		log = SimpleNamespace(
			log=[entry],
			current=entry,
			complete=lambda flag: None,
			mutated={id(body): change, id(npc): None},
		)
		store = SimpleNamespace(
			_npc_store_items=lambda: [("npc1", npc)],
			_npc_needs_restore=lambda value: "left" not in value["appearance"],
		)
		api = SimpleNamespace(
			game=SimpleNamespace(log=log),
			store=store,
			write_log=print,
			revertable=SimpleNamespace(RevertableDict=Mapping),
		)

		with ExitStack() as cleanup:
			replace(cleanup, stock, "_legacy_graph_dirty", dirty)
			replace(cleanup, stock, "_legacy_graph_unsafe", False)
			replace(cleanup, stock, "_legacy_graph_records", [])
			replace(cleanup, stock, "_prune_derived_history", lambda api: None)
			replace(cleanup, stock, "_store_roots", lambda api: {})
			replace(cleanup, stock, "_snapshot_graph", lambda *args: iter([npc]))
			copies = []
			if optimized:
				make_defaults = history._appearance_defaults

				def counted(items, *args):
					fields = make_defaults(items, *args)
					copies.append(fields)
					return fields

				replace(cleanup, history, "_appearance_defaults", counted)
				history.install(api, cleanup, stock, records)
			if sparse:
				del body["left"]
				replace(
					cleanup,
					stock._PortableNpcSnapshot,
					"source",
					lambda self, value: dict(npc, appearance=dict(body, left=shared)),
				)

			try:
				with stock._portable_npc_snapshot(api):
					fields = dict(entry.objects[0][1])
					assert fields["name"] is None
					assert fields["left"] is dict(log.mutated[id(body)][1])["left"]
					if not sparse:
						assert fields["left"] is fields["right"] and fields["left"] is not shared
					result = entry.objects[0][1], log.mutated[id(body)][1]
					raise OSError("test")
			except OSError as error:
				assert str(error) == "test"

			assert entry.objects[0] is row and log.mutated[id(body)] is change
			assert ("left" not in body) == sparse
			if optimized and not sparse:
				assert len(copies) == 1
				shared.append(7)
				with stock._portable_npc_snapshot(api):
					assert len(copies) == 2
					assert dict(entry.objects[0][1])["left"] == shared
					assert copies[0]["left"] == [0, False, None]
				assert entry.objects[0] is row and log.mutated[id(body)] is change
			return result

	for dirty in (False, True):
		for sparse in (False, True):
			assert run(True, dirty, sparse) == run(False, dirty, sparse)


if __name__ == "__main__":
	check_reached()
	check_containers()
	check_native_reach()
	check_purge_comparison()
	check_purge()
	check_snapshot()
	check_blocking_flush()
	check_history_columns()
	check_frozen()
	check_physical_copy()
	check_page_copy()
	check_history_fields()
	check_history()
	check_deferred_history()
	check_empty_state()
	check_record_fields()
	check_record_recovery()
	check_empty_history()
	check_page_restore()
	check_flat_fields()
	check_work_watches()
	check_defaults()
	check_text()
	check_page_order()
	check_page_sizes()
	check_page_bytes()
	check_archive()
	print("world: graph, rollback, formatting, ZIP OK")
