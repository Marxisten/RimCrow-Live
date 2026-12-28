"""One cancellable preview per application. Frontend passes IDs, never file paths."""
import threading
import time
import uuid

from backend.managers.version_locks import LockError
from backend.utils.logger import logger


class VersionJobs:
    def __init__(self):
        self.lock = threading.RLock()
        self.state = {}
        self.plan = None
        self.cancel = threading.Event()

    def busy(self):
        with self.lock:
            return self.state.get("stage") == "applying"

    def _validate(self, token):
        if not token or token != self.state.get("token"):
            raise LockError("预览已过期，请重新检查")

    def _set(self, **values):
        with self.lock:
            if values.get("stage") in {"done", "cancelled", "error"}:
                self.plan = None
            self.state.update(values)

    def _progress(self, index, key):
        self._set(current=index, package=key)

    def _run(self, task, stage):
        def worker():
            try:
                result = task()
                self._set(stage=stage, result=result, finished=time.monotonic())
            except InterruptedError:
                self._set(stage="cancelled")
            except LockError as exc:
                self._set(stage="error", message=str(exc))
            except Exception:
                logger.exception("版本操作未完成")
                self._set(stage="error", message="操作未完成，请检查磁盘空间、文件占用和快照完整性")
        threading.Thread(target=worker, name="RimCrow version " + stage, daemon=stage!="done").start()

    def start(self, factory, total):
        with self.lock:
            if self.state.get("stage") in {"preparing", "applying"}:
                raise LockError("另一项版本任务正在进行")
            self.plan = None
            self.cancel = threading.Event()
            token = uuid.uuid4().hex
            self.state = dict(token=token, stage="preparing", total=total, current=0)
            def prepare():
                self.plan = factory(self.cancel, self._progress)
                rows = self.plan.inspect()
                if self.cancel.is_set():
                    raise InterruptedError()
                return rows
            self._run(prepare, "ready")
            return token

    def apply(self, token, keys, commit):
        with self.lock:
            self._validate(token)
            if self.state["stage"]!="ready" or self.cancel.is_set() or time.monotonic()-self.state["finished"]>1800:
                raise LockError("预览已过期，请重新检查")
            self.state = dict(token=token, stage="applying", total=len(keys), current=0)
            self._run(lambda: commit(self.plan, keys), "done")

    def status(self, token, cancel):
        with self.lock:
            self._validate(token)
            if cancel:
                self.cancel.set()
            return dict(self.state)


jobs = VersionJobs()
