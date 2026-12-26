"""Переключатель локального мода. До первого включения не импортирует ap_npc."""

import functools
import importlib.util
import os
import sys
from contextlib import ExitStack
from types import SimpleNamespace

_TICK = "_rnpc_routine_tick_changed_steps"
_EVENT = "someone_from_rnpcs"
_HELPERS = (
	"rnpc_routine_context",
	"_rnpc_routine_advance",
	"_rnpc_routine_plan",
	"rnpc_routine_deadline",
	"rnpc_coordinate_couple_outings",
	"rnpc_activity_bout_in_progress",
	"_rnpc_routine_release_pair",
)


def _package(folder):
	if __package__ == "modifications.academy_performance_mod":
		# Виртуальная файловая система сама разрешает относительные импорты.
		from . import ap_npc
		return ap_npc
	path = os.path.join(folder, "ap_npc.py")
	module = sys.modules.get("ap_npc")
	if module is not None:
		if not os.path.samefile(module.__file__, path):
			raise RuntimeError("another ap_npc is loaded")
		return module

	spec = importlib.util.spec_from_file_location("ap_npc", path)
	module = importlib.util.module_from_spec(spec)
	sys.modules["ap_npc"] = module
	try:
		spec.loader.exec_module(module)
	except Exception:
		del sys.modules["ap_npc"]
		raise
	return module


def _route(original):
	# После init замена имени в store попала бы в журнал отката и сохранения.
	# Ссылка в store постоянна. Меняется только адресат вызова в обычном Python.
	@functools.wraps(original)
	def dispatch(*args, **kwargs):
		return dispatch.target(*args, **kwargs)

	dispatch.target = original
	return dispatch


class Switch:
	"""Хранит функции одного запуска игры вне откатываемого состояния Ren'Py."""

	def __init__(self, store, folder, log, api=None, threads=None):
		self.store = store
		self.folder = folder
		self.log = log
		self.api = api
		self.threads = threads
		names = (_TICK, *_HELPERS)
		if api is not None and callable(getattr(store, _EVENT, None)):
			names += (_EVENT,)
		self.originals = {name: getattr(store, name) for name in names}
		self.routes = {name: _route(fn) for name, fn in self.originals.items()}
		self.hooks = None
		self.active = None
		self.module = None
		self._select(self.originals)

	def register(self):
		"""Привязывает постоянные точки входа один раз, до снимка чистого store."""
		for name, route in self.routes.items():
			setattr(self.store, name, route)

	def _select(self, targets):
		for name, route in self.routes.items():
			route.target = targets[name]
		self.routes[_TICK]._ap_installed = targets is not self.originals
		if _EVENT in self.routes:
			self.routes[_EVENT]._ap_events = targets[_EVENT] is not self.originals[_EVENT]

	def _enable(self):
		if self.hooks is None:
			targets = SimpleNamespace(**self.originals)
			self.module.prepare(self.store, targets, self.folder, self.threads, self.log, self.api)
			self.hooks = vars(targets)

		with ExitStack() as cleanup:
			self.module.attach(self.store, self.folder, self.api, cleanup)
			self._select(self.hooks)
			self.active = cleanup.pop_all()

	def apply(self, enabled):
		"""Применяет состояние менеджера. При ошибке оставляет штатные обработчики."""
		if enabled == (self.active is not None):
			return enabled
		try:
			if self.module is None:
				self.module = _package(self.folder)
			with self.module.diagnostics.transition(self.log, enabled, len(self.routes)):
				if enabled:
					self._enable()
				else:
					self._select(self.originals)
					self.active.close()
					self.active = None
		except Exception as exc:
			self._select(self.originals)
			self.active = None
			if self.module is None:
				_log(self.log, "module unavailable: " + str(exc))
			return False
		return enabled


def _log(log, message):
	try:
		log("Academy Performance: " + message)
	except Exception:
		pass


def connect(api, folder, enabled):
	"""Подключает выбор менеджера 0.984 после регистрации карточки в init.rpy."""
	store = api.store
	refresh = store.refresh_searchpath
	if getattr(refresh, "_ap_manager", False):
		return
	name = os.path.basename(folder)
	switch = Switch(store, folder, api.write_log, api)

	@functools.wraps(refresh)
	def update(*args, **kwargs):
		nonlocal enabled
		result = refresh(*args, **kwargs)
		# Менеджер уже закончил запись. При сбое записи верим состоянию на диске.
		try:
			requested = store.get_mod_state(name) == "enabled"
			if requested != enabled:
				enabled = requested
				switch.apply(enabled)
		except Exception as exc:
			_log(api.write_log, "manager state unavailable: " + str(exc))
		return result

	update._ap_manager = True
	switch.register()
	store.refresh_searchpath = update
	# В 0.984 штатная кнопка сообщает о смене мода отдельно от обновления путей.
	if hasattr(store, "academy_mod_changed"):
		changed = store.academy_mod_changed

		@functools.wraps(changed)
		def after_change(folder_name):
			result = changed(folder_name)
			if folder_name == name:
				update()
			return result

		store.academy_mod_changed = after_change
	if enabled:
		switch.apply(True)
	else:
		_log(api.write_log, "disabled")
