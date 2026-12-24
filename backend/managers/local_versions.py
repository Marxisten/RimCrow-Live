"""Keep one real folder per package in each scanned root. Siblings hold cold copies."""
import hashlib
import os
import re
import shutil
import stat
import threading
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path


_LOCK = threading.RLock()
_ID = re.compile("[a-f0-9]{64}")


def _plain(path):
    if path.is_symlink() or (getattr(path.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("Cannot archive linked directories")


def _about(path):
    _plain(path)
    folder = path / "About"
    _plain(folder)
    entry = folder / "About.xml"
    if not entry.exists():
        entry = folder / "About.xml.disabled"
    _plain(entry)
    root = ET.parse(entry).getroot()
    values = {node.tag.lower(): (node.text or "").strip() for node in root}
    pid = re.sub(r"_(steam|local)$", "", values.get("packageid", "").lower())
    return {"package_id": pid, "name": values.get("name") or path.name,
            "version": values.get("modversion") or values.get("version", ""),
            "modified": int(entry.stat().st_mtime * 1000), "disabled": entry.name.endswith(".disabled")}


def _digest(path, cancel=None):
    result = hashlib.sha256()
    _plain(path)
    def fail(error):
        raise error
    for directory, folders, files in os.walk(path, onerror=fail):
        folders.sort()
        for name in folders:
            _plain(Path(directory) / name)
        for name in sorted(files):
            if cancel and cancel.is_set():
                raise InterruptedError()
            item = Path(directory) / name
            _plain(item)
            result.update(item.relative_to(path).as_posix().encode("utf-8") + b"\0")
            with item.open("rb") as stream:
                result.update(hashlib.file_digest(stream, "sha256").digest())
    return result.hexdigest()


class LocalVersions:
    def __init__(self, slot, package_id):
        self.slot = Path(slot).absolute()
        self.pid = str(package_id or "").strip().lower()
        root = self.slot.parent
        if not self.pid or not root.name:
            raise ValueError("Missing local package")
        key = hashlib.sha256((self.pid + "\0" + self.slot.name.casefold()).encode()).hexdigest()[:32]
        self.folder = root.parent / ("." + root.name + ".RimCrowVersions") / key

    @staticmethod
    def index(root):
        by_package = {}
        for entry in Path(root).iterdir():
            try:
                pid = _about(entry)["package_id"]
            except (OSError, ET.ParseError, ValueError):
                continue
            if pid:
                by_package[pid] = entry if pid not in by_package else None
        return by_package

    @staticmethod
    def find(root, package_id):
        return LocalVersions.index(root).get(package_id.lower())

    def _check(self, path):
        info = _about(path)
        if info["package_id"] != self.pid:
            raise ValueError("Package ID mismatch")
        return info

    def identity(self):
        self._check(self.slot)
        return _digest(self.slot)

    def _guard(self):
        for folder in (self.slot.parent, self.folder.parent, self.folder):
            _plain(folder)

    def _mark(self, identity):
        temp = self.folder / (uuid.uuid4().hex + ".tmp")
        temp.write_text(identity, encoding="ascii")
        temp.replace(self.folder / "current")

    def items(self):
        if not self.folder.is_dir():
            return []
        with _LOCK:
            self._guard()
            copies = [p for p in self.folder.iterdir() if _ID.fullmatch(p.name) and p.is_dir()]
            if not copies:
                return []
            current = self.folder / "current"
            identity = current.read_text(encoding="ascii") if current.is_file() else ""
            if not _ID.fullmatch(identity):
                identity = _digest(self.slot)
            live = self._check(self.slot)
            if not live["version"]:
                return []
            items = [dict(live, id=identity, current=True)]
            for copy in copies:
                info = self._check(copy)
                if info["version"] == live["version"] and copy.name != identity:
                    items.append(dict(info, id=copy.name, current=False))
            return sorted(items, key=lambda item: item["modified"], reverse=True) if len(items) > 1 else []

    def save(self, src, cancel=None):
        src = Path(src).absolute()
        with _LOCK:
            new, live = self._check(src), self._check(self.slot)
            if new["disabled"] or live["disabled"]:
                raise ValueError("Cannot replace disabled package")
            coexist = bool(new["version"]) and new["version"] == live["version"]
            if self.folder.parent.exists():
                _plain(self.folder.parent)
            self.folder.mkdir(parents=True, exist_ok=True)
            self._guard()
            incoming = _digest(src, cancel)
            old = _digest(self.slot, cancel)
            self._mark(old)
            dest = self.folder / incoming
            if incoming == old or (coexist and dest.exists()):
                return False
            temp = self.folder / ("staging-" + uuid.uuid4().hex)

            def copy(source, target):
                if cancel and cancel.is_set():
                    raise InterruptedError()
                return shutil.copy2(source, target)

            try:
                shutil.copytree(src, temp, copy_function=copy, symlinks=True)
                if _digest(temp, cancel) != incoming:
                    raise ValueError("Source changed during copy")
                if coexist:
                    temp.rename(dest)
                else:
                    # Other versions and unversioned updates replace the one live folder.
                    backup = self.folder / ("replacing-" + uuid.uuid4().hex)
                    self.slot.rename(backup)
                    try:
                        temp.rename(self.slot)
                        self._mark(incoming)
                    except Exception:
                        if self.slot.exists():
                            self.slot.rename(temp)
                        backup.rename(self.slot)
                        self._mark(old)
                        raise
                    if backup.resolve().parent == self.folder.resolve():
                        shutil.rmtree(backup)
            finally:
                if temp.is_dir() and temp.resolve().parent == self.folder.resolve():
                    shutil.rmtree(temp)
            return True

    def select(self, identity, refresh):
        if not _ID.fullmatch(identity):
            raise ValueError("Invalid version ID")
        with _LOCK:
            self._guard()
            chosen = self.folder / identity
            live, other = self._check(self.slot), self._check(chosen)
            if live["disabled"] or other["disabled"] or not live["version"] or live["version"] != other["version"]:
                raise ValueError("Disabled package or incompatible version")
            if _digest(chosen) != identity:
                raise ValueError("Archive has been modified")
            old = _digest(self.slot)
            backup = self.folder / old
            if backup.exists():
                raise ValueError("Duplicate current version")
            # Same-volume renames keep the active slot path (and profile references) stable.
            self.slot.rename(backup)
            try:
                chosen.rename(self.slot)
                self._mark(identity)
                refresh()
            except Exception:
                if self.slot.exists():
                    self.slot.rename(chosen)
                backup.rename(self.slot)
                self._mark(old)
                raise
