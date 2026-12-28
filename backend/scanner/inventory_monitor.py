"""Watch only files that define mod membership, without walking mod contents."""
import logging
import os
import threading
import time
from backend.utils.tools import is_copy_stage

if os.name == "nt":
    try:
        import win32event
        import win32file
    except ImportError:
        win32file = None
else:
    win32file = None


logger = logging.getLogger(__name__)


class InventoryMonitor:
    INTERVAL = 2.0
    MAX_DIRTY_POLLS = 5

    def __init__(self, scope, notify, link_prefix, maintenance=None, *, busy=None):
        self.maintenance = maintenance
        self.busy = busy
        self._watches = {}
        self._watch_scope = None
        self._next_safety_check = 0
        self.scope = scope
        self.notify = notify
        self.link_prefix = link_prefix.casefold()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._baseline = None
        self._pending = None
        self._dirty_polls = 0

    def start(self):
        with self._lock:
            if self._thread is None and not self._stop.is_set():
                self._thread = threading.Thread(target=self._run, name="mod-inventory", daemon=True)
                self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=self.INTERVAL)
        with self._lock:
            self._close_watches()

    def _close_watches(self):
        for handle in self._watches.values():
            try:
                win32file.FindCloseChangeNotification(handle)
            except (OSError, win32file.error):
                pass
        self._watches.clear()
        self._watch_scope = None

    def _needs_snapshot(self, scope):
        """Wake on Windows directory events. Still verify metadata periodically."""
        if not win32file:
            return True
        now = time.monotonic()
        try:
            if scope != self._watch_scope:
                self._close_watches()
                self._watch_scope = scope
                self._next_safety_check = 0
            changed = now >= self._next_safety_check
            for root in scope[1]:
                handle = self._watches.get(root)
                if handle is None:
                    if not os.path.isdir(root):
                        continue
                    # File/dir names, file size, last write. One recursive handle per root.
                    self._watches[root] = win32file.FindFirstChangeNotification(root, True, 1 | 2 | 8 | 16)
                    changed = True
                elif win32event.WaitForSingleObject(handle, 0) == win32event.WAIT_OBJECT_0:
                    win32file.FindNextChangeNotification(handle)
                    changed = True
            return changed or self._pending is not None or self._baseline is None
        except (OSError, win32file.error):
            self._close_watches()
            return True

    def _run(self):
        next_maintenance = 0
        while not self._stop.is_set():
            if self.maintenance and time.monotonic() >= next_maintenance:
                next_maintenance = time.monotonic() + 60
                try:
                    self.maintenance()
                except Exception:
                    logger.exception("Mod trash maintenance failed")
            try:
                self.poll(automatic=True)
            except Exception:
                logger.exception("Mod inventory monitor failed")
            self._stop.wait(self.INTERVAL)

    def _snapshot(self, scope):
        entries = set()
        for root in scope[1]:
            try:
                folders = os.scandir(root)
            except FileNotFoundError:
                continue
            with folders:
                for folder in folders:
                    if folder.name.casefold().startswith(self.link_prefix) or is_copy_stage(folder.name) or not folder.is_dir():
                        continue
                    # Steam may create the directory long before About.xml is ready.
                    for name in ("About.xml", "About.xml.disabled"):
                        try:
                            stat = os.stat(os.path.join(folder.path, "About", name))
                        except (FileNotFoundError, NotADirectoryError):
                            continue
                        if stat.st_size:
                            entries.add((folder.path, name, stat.st_mtime_ns, stat.st_size))
                        break
        return scope, entries

    def _remember(self, snapshot):
        self._baseline = snapshot
        self._pending = None
        self._dirty_polls = 0

    def acknowledge(self):
        # Take the baseline BEFORE a full scan. Changes while scanning still need a follow-up.
        self.poll(acknowledge=True, automatic=True)

    def poll(self, *, acknowledge=False, automatic=False):
        with self._lock:
            if self._stop.is_set() or (self.busy and self.busy()):
                return
            scope = self.scope()
            if not scope:
                self._close_watches()
                self._remember(None)
                return
            if automatic and not self._needs_snapshot(scope):
                return
            try:
                snapshot = self._snapshot(scope)
            except OSError:
                # Locked or temporarily inaccessible roots are not evidence of deletion.
                self._next_safety_check = 0
                return
            if self.busy and self.busy():
                self._next_safety_check = 0
                return
            self._next_safety_check = time.monotonic() + 90
            if acknowledge or self._baseline is None or scope != self._baseline[0] or snapshot == self._baseline:
                self._remember(snapshot)
                return
            self._dirty_polls += 1
            if snapshot != self._pending and self._dirty_polls < self.MAX_DIRTY_POLLS:
                self._pending = snapshot
                return
            self._remember(snapshot)
        if not self._stop.is_set():
            self.notify(scope[0])
