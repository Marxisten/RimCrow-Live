"""Persistent, application-owned Mod trash. Steam subscription state is independent."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import threading
import time
import uuid

from backend.settings import DATA_DIR
from backend.utils.logger import logger


def path_key(path):
    return os.path.normcase(os.path.normpath(str(path)))


class ModTrash:
    RETENTION = 15 * 24 * 60 * 60

    def __init__(self, root: Path):
        self.root = root
        self._lock = threading.RLock()

    def _read(self):
        try:
            return json.loads((self.root / "index.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}

    def _write(self, items):
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.root / "index.tmp"
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(items, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.root / "index.json")

    def _payload(self, key):
        # Expiry must only ever remove our own UUID directory, never an original path.
        if uuid.UUID(hex=key).hex != key:
            raise ValueError("Invalid trash entry")
        files = self.root / "files"
        payload = files / key
        if files.resolve() != self.root.resolve() / "files" or payload.resolve() != files.resolve() / key:
            raise ValueError("Invalid trash directory")
        return payload

    def entries(self):
        with self._lock:
            return list(reversed(self._read().values()))

    def blocked_paths(self):
        return {path_key(item["path"]) for item in self.entries()}

    def put(self, asset):
        source = Path(asset["path"])
        if (not source.is_absolute() or not source.is_dir() or source.is_symlink()
                or source.resolve() != source.parent.resolve() / source.name
                or self.root.resolve().is_relative_to(source.resolve())
                or source.resolve().is_relative_to(self.root.resolve())
                or asset.get("source") in {"dlc", "core"}):
            raise ValueError("Invalid Mod folder")
        with self._lock:
            items = self._read()
            if any(path_key(item["path"]) == path_key(source) for item in items.values()):
                raise FileExistsError(source)
            key = uuid.uuid4().hex
            dest = self._payload(key)
            dest.parent.mkdir(parents=True, exist_ok=True)
            now = int(time.time())
            items[key] = {
                **{k: asset.get(k) for k in ("name", "package_id", "workshop_id", "path", "store", "source")},
                "id": key, "deleted_at": now, "expires_at": now + self.RETENTION, "expired": False,
            }
            # Commit the manifest before moving, including on cross-volume moves.
            self._write(items)
            try:
                shutil.move(str(source), str(dest))
            except Exception:
                if not dest.exists():
                    del items[key]
                    self._write(items)
                # A failed cross-volume move can leave the only complete copy here.
                # Keep it recoverable and never purge an interrupted transfer.
                else:
                    items[key]["interrupted"] = True
                    self._write(items)
                raise
            return key

    def _condition(self, item):
        if item.get("interrupted"):
            return "interrupted"
        if item["expired"] or time.time() >= item["expires_at"]:
            return "expired"
        try:
            target = Path(item["path"])
            if os.path.lexists(target):
                return "occupied"
            if not target.is_absolute() or not target.parent.is_dir() or not self._payload(item["id"]).is_dir():
                return "invalid"
        except (OSError, ValueError, KeyError):
            return "invalid"
        return "ready"

    def inventory(self):
        with self._lock:
            return [{**item, "condition": self._condition(item)} for item in self.entries()]

    def restore_selected(self, keys):
        # Only IDs from the cache index are accepted. Recheck before each move.
        result = {}
        with self._lock:
            records = self._read()
            for key in dict.fromkeys(keys):
                item = records.get(key)
                status = self._condition(item) if item else "invalid"
                if status == "ready":
                    try:
                        self.restore(key)
                        status = "restored"
                    except FileExistsError:
                        status = "occupied"
                    except (OSError, KeyError, ValueError, shutil.Error):
                        status = "invalid"
                result[key] = status
        return result

    def restore(self, key):
        with self._lock:
            items = self._read()
            item = items[key]
            if item.get("interrupted") or item["expired"] or time.time() >= item["expires_at"]:
                raise FileNotFoundError(key)
            source = self._payload(key)
            target = Path(item["path"])
            if os.path.lexists(target):
                raise FileExistsError(target)
            if not target.is_absolute() or not target.parent.is_dir() or not source.is_dir():
                raise FileNotFoundError(target)
            shutil.move(str(source), str(target))
            del items[key]
            self._write(items)

    def release(self, key):
        """Forget only an expired exclusion. No file or subscription operations."""
        with self._lock:
            items = self._read()
            if not items[key]["expired"]:
                raise ValueError("Mod files have not expired")
            del items[key]
            self._write(items)

    def purge_expired(self, now=None):
        now = time.time() if now is None else now
        with self._lock:
            items = self._read()
            changed = False
            for key, item in items.items():
                if item["expired"] or item.get("interrupted") or item["expires_at"] > now:
                    continue
                try:
                    payload = self._payload(key)
                    if payload.exists():
                        shutil.rmtree(payload)
                except (OSError, ValueError):
                    logger.exception("Cannot purge cached Mod %s", key)
                    continue
                # Retain the exclusion so Steam cannot silently re-enable a removed item.
                item["expired"] = True
                changed = True
            if changed:
                self._write(items)


mod_trash = ModTrash(DATA_DIR / "mod_trash")
