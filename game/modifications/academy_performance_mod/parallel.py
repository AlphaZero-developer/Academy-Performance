"""Optional precomputation. Only plain snapshots leave the game."""
import os
import sys
import time

from .diagnostics import stats
from .hooks import known_source

SOURCE = "31b90cef31237dba8e197634fae6a09a661dd55c975b10d8354fc2739b10dadc"
COUNT = 4
MIN_ROWS = 256
IDLE = 30


def create(api, folder, ar):
    try:
        if (sys.platform not in ("win32", "linux", "darwin") or getattr(api, "mobile", False)
                or getattr(api, "web", False) or (os.cpu_count() or 1) < COUNT
                or os.getenv("ACADEMY_NPC_PROCESSES") == "0"):
            return None
        # Do not bypass another mod's scheduling functions.
        if (any(getattr(getattr(ar, name, None), "__globals__", None) is not vars(ar)
                for name in ("decision", "next_update", "_attendance", "_work_spec"))
                or not (getattr(ar.advance, "__globals__", None) is vars(ar)
                        or getattr(ar.advance, "_ap_schedule", False))):
            return None
        import subprocess
        import threading
        import queue
        import atexit
        base = api.config.basedir
        name = "pythonw.exe" if sys.platform == "win32" else "python"
        candidates = [os.path.join(os.path.dirname(sys.executable), name)]
        if sys.platform == "win32":
            candidates.append(os.path.join(base, "lib", "py3-windows-x86_64", name))
        exe = next((p for p in candidates if os.path.isfile(p)), None)
        worker = os.path.join(folder, "worker.py")
        source = os.path.join(api.config.gamedir, "python-packages", "academy_npc_routines.py")
        if not (exe and os.path.isfile(worker) and os.path.isfile(source) and known_source(ar, {SOURCE})):
            return None
        pool = Pool([exe, "-I", "-B", worker, source, SOURCE], ar, subprocess, threading, queue)
        runtime = getattr(getattr(api, "store", None), "academy_distribution_runtime", None)
        pool.runtime = runtime
        pool.force = os.getenv("ACADEMY_NPC_PROCESSES") == "4"
        atexit.register(pool.close)
        return pool
    except Exception:
        return None


class Pool:
    elapsed = 0.0
    closed = False

    def __init__(self, command, ar, sp, threading, queue):
        self.command, self.ar = command, ar
        self.sp, self.threading, self.queue = sp, threading, queue
        self.lanes = []
        self.children = set()
        self.lock = threading.Lock()

    def close(self):
        import atexit
        self.closed = True
        atexit.unregister(self.close)
        self.stop()

    def stop(self, expired=None):
        with self.lock:
            if expired is not None and expired not in self.lanes:
                return
            for proc in self.children:
                try:
                    proc.kill()
                except OSError:
                    pass
            for lane in self.lanes:
                lane.put(None)
            self.lanes.clear()

    def run(self, lane):
        import marshal
        proc = None
        try:
            proc = self.sp.Popen(self.command, stdin=self.sp.PIPE, stdout=self.sp.PIPE,
                                 stderr=self.sp.DEVNULL, creationflags=getattr(self.sp, "CREATE_NO_WINDOW", 0))
            with self.lock:
                if lane not in self.lanes:
                    return
                self.children.add(proc)
            while True:
                try:
                    item = lane.get(timeout=IDLE)
                except self.queue.Empty:
                    self.stop(lane)
                    return
                if item is None:
                    return
                keys, ready, pending, header = item
                data = marshal.dumps((header, keys))
                proc.stdin.write(len(data).to_bytes(4, "little") + data)
                proc.stdin.flush()
                size = int.from_bytes(proc.stdout.read(4), "little")
                results = marshal.loads(proc.stdout.read(size))
                if len(results) != len(keys):
                    raise ValueError("incomplete batch")
                ready.update(zip((k for k, _ in keys), results))
                pending.set()
                del item, keys, ready, results
        except Exception:
            if lane in self.lanes:
                stats["parallel_errors"] += 1
                self.close()
        finally:
            if proc is not None:
                with self.lock:
                    self.children.discard(proc)
                if proc.poll() is None:
                    proc.kill()
                proc.wait()
                for stream in (proc.stdin, proc.stdout):
                    try:
                        stream.close()
                    except OSError:
                        pass

    def eligible(self, now):
        if self.closed or self.elapsed < .016 or type(now) is not int:
            return False
        if self.force:
            return True
        last = getattr(self.runtime, "_last_now", None)
        since = getattr(self.runtime, "_continuous_since", None)
        return (type(last) is int and type(since) is int and 0 <= now - last <= 1
                and now - since >= 30)

    def dispatch(self, keys, header):
        try:
            if self.lanes and not all(event.is_set() for event in self.pending):
                if time.monotonic() - self.started > 3:
                    self.close()
                return None
            ready = {}
            with self.lock:
                if self.closed:
                    return None
                if not self.lanes:
                    self.lanes = [self.queue.SimpleQueue() for _ in range(COUNT)]
                    for lane in self.lanes:
                        self.threading.Thread(target=self.run, args=(lane,), daemon=True).start()
                    stats["parallel_starts"] += 1
                self.started = time.monotonic()
                self.pending = [self.threading.Event() for _ in self.lanes]
                for i, lane in enumerate(self.lanes):
                    lane.put((keys[i::COUNT], ready, self.pending[i], header))
            stats["parallel_batches"] += 1
            # Release the GIL for pipe readers, with one shared time budget.
            deadline = time.monotonic() + .002
            for event in self.pending:
                if not event.wait(max(0, deadline - time.monotonic())):
                    break
            return ready
        except Exception:
            stats["parallel_errors"] += 1
            self.close()
            return None
