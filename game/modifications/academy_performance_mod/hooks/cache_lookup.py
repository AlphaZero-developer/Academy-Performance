"""Повторное использование индекса старых анкет в пределах одного снимка."""

from contextvars import ContextVar
from functools import wraps
import os

from . import replace


class _EmptyIndex:
    def latest(self, prefixes):
        return None


_EMPTY = _EmptyIndex()


def _empty(folder, stamp, current):
    # Любая запись с расширением .pkl требует полного выбора по дате,
    # в том числе если это ссылка или тип файла недоступен.
    try:
        with os.scandir(folder) as entries:
            if any(entry.name.endswith(".pkl") for entry in entries):
                return False
        return stamp(folder) == current
    except OSError:
        return False


def install(saves, cleanup):
    original = getattr(saves, "_legacy_index", None)
    stamp = getattr(saves, "_directory_stamp", None)
    indexes = getattr(saves, "_legacy_indexes", None)
    if (getattr(original, "__globals__", None) is not vars(saves)
            or getattr(stamp, "__globals__", None) is not vars(saves) or indexes is None):
        return
    scope = ContextVar("ap_snapshot_directory", default=None)
    snapshot = saves._PortableNpcSnapshot
    prepare = snapshot.prepare

    @wraps(prepare)
    def scoped(instance):
        token = scope.set({})
        try:
            return prepare(instance)
        finally:
            scope.reset(token)

    @wraps(original)
    def lookup(folder, owner):
        cache = scope.get()
        if cache is None or type(folder) is not str or type(owner) is not str:
            return original(folder, owner)
        try:
            current = stamp(folder)
        except OSError:
            return original(folder, owner)
        key = folder, owner
        record = cache.get(key)
        if record is not None:
            previous, identity, index, result = record
            if (previous == current and indexes.get(identity) is index
                    and not index.cancelled.is_set() and index.stamp == current):
                indexes.move_to_end(identity)
                return result
        index = original(folder, owner)
        if index.stamp != current or not current[1]:
            return index
        identity = next((k for k, item in indexes.copy().items() if item is index), None)
        if identity is None:
            return index
        result = _EMPTY if _empty(folder, stamp, current) else index
        cache[key] = current, identity, index, result
        return result

    replace(cleanup, snapshot, "prepare", scoped)
    replace(cleanup, saves, "_legacy_index", lookup)
