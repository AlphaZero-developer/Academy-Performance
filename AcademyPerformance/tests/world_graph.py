"""Сверка обоих обходчиков со штатной реализацией локальной игры."""

import ast
import copy
import io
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
	calls = []
	run(rows, lambda: calls.append(1))
	with ExitStack() as cleanup:
		purge.install(api, cleanup, engine, None)
		assert run(rows) == expected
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

		root = fixture()
		pairs = [("name", "a"), ("active", True), ("count", 0), ("empty", None)]
		pairs.extend([("record", root), (root, 1), ("flags", pairs)])
		long_list = pairs * 20
		long_list.append(long_list)
		long_dict = {str(i): item for i, item in enumerate(long_list)}
		for value in (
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
		assert cache.compress(raw, 1) == blob and cache._size == cost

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
		assert cache.decompress(blob) == raw
		for index in range(5):
			cache.compress(bytes([index]) * (page_bytes._MAX_BYTES // 3), 1)
		assert len(cache._entries) == 2 and cache._size <= page_bytes._MAX_BYTES
		callbacks[0]()
		assert cache._size == 0 and not cache._entries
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
	source = Mapping((str(i), i) for i in range(102))
	source.update(empty=None, zero=0, flag=False)
	name = "academy_distribution_runtime"
	with ExitStack() as cleanup:
		if name in sys.modules:
			cleanup.callback(sys.modules.__setitem__, name, sys.modules[name])
		else:
			cleanup.callback(sys.modules.pop, name)
		sys.modules[name] = runtime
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
	check_history()
	check_empty_history()
	check_page_restore()
	check_flat_fields()
	check_defaults()
	check_text()
	check_page_order()
	check_page_bytes()
	check_archive()
	print("world: graph, rollback, formatting, ZIP OK")
