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
from backend.utils.tools import is_copy_stage


_LOCK = threading.RLock()
_ID = re.compile("[a-f0-9]{64}")


def _long(path):
    """The extra digest component easily exceeds MAX_PATH on Windows."""
    path = Path(path).absolute()
    name = str(path)
    if os.name != "nt" or name.startswith("\\\\?\\"):
        return path
    return Path("\\\\?\\UNC\\" + name[2:] if name.startswith("\\\\") else "\\\\?\\" + name)


def _plain(path):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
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


def _digest(path, cancel=None, *, metrics=None, metadata_only=False):
    """Hash relative names and contents, with a cheap recheck of names, sizes and mtimes.

    Retain the old ordering and digest format so pre-lock revisions stay usable.
    On Windows scandir already has the size, mtime and reparse flag for each file.
    """
    path = _long(path)
    result = hashlib.sha256()
    stamp = hashlib.sha256()
    size = 0
    _plain(path)
    stack = [(str(path), "")]
    while stack:
        directory, prefix = stack.pop()
        children = []
        with os.scandir(directory) as it:
            entries = sorted(it, key=lambda x: x.name)
        for entry in entries:
            if cancel and cancel.is_set():
                raise InterruptedError()
            info = entry.stat(follow_symlinks=False)
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError("Cannot archive linked files")
            relative = prefix + entry.name
            if stat.S_ISDIR(info.st_mode):
                children.append((entry.path, relative + "/"))
                continue
            if not stat.S_ISREG(info.st_mode):
                raise ValueError("Cannot archive special files")
            name = relative.encode("utf-8") + b"\0"
            if metrics is not None or metadata_only:
                size += info.st_size
                stamp.update(name)
                stamp.update(f"{info.st_size}:{info.st_mtime_ns}\0".encode())
            if not metadata_only:
                result.update(name)
                with open(entry.path, "rb") as stream:
                    result.update(hashlib.file_digest(stream, "sha256").digest())
        stack.extend(reversed(children))
    if metadata_only:
        return stamp.hexdigest()
    if metrics is not None:
        metrics.update(size=size, stamp=stamp.hexdigest())
    return result.hexdigest()


class LocalVersions:
    def __init__(self, slot, package_id):
        self.slot = Path(slot).absolute()
        self.pid = str(package_id or "").strip().lower()
        root = self.slot.parent
        if not self.pid or not root.name:
            raise ValueError("Missing local package")
        key = hashlib.sha256((self.pid + "\0" + self.slot.name.casefold()).encode()).hexdigest()[:32]
        self.folder = _long(root.parent / ("." + root.name + ".RimCrowVersions") / key)

    @staticmethod
    def index(root, cancel=None):
        by_package = {}
        for entry in Path(root).iterdir():
            if cancel and cancel.is_set():
                raise InterruptedError()
            if is_copy_stage(entry.name):
                continue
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

    @property
    def snapshots(self):
        return self.folder / "snapshots"

    def prepare(self):
        # Validate each parent before creating children. Never follow a directory junction.
        _plain(self.slot.parent)
        for path in (self.folder.parent, self.folder, self.snapshots):
            path.mkdir(exist_ok=True)
            _plain(path)

    def check_owner(self, owner=None):
        if not self.folder.exists():
            return
        self._guard()
        if any(marker.name != owner for marker in self.folder.glob("pin-*.lock")):
            raise ValueError("该本地版本已锁定，请在版本锁定中管理")

    def snapshot(self, source, identity, cancel=None):
        """Keep a verified, independent copy outside the game scan roots."""
        if not _ID.fullmatch(identity):
            raise ValueError("Invalid snapshot identity")
        self.prepare()
        target = self.snapshots / identity
        self._check(source)
        if target.exists():
            self._check(target)
            if _digest(target, cancel) != identity:
                raise ValueError("历史副本已损坏，保留原文件")
            return target
        stage = self.folder / ("staging-" + uuid.uuid4().hex)
        try:
            self.copy_verified(source, stage, identity, cancel)
            stage.rename(target)
        finally:
            self.discard_stage(stage)
        return target

    def discard_stage(self, stage):
        if stage.is_dir() and stage.resolve().parent == self.folder.resolve() and re.fullmatch(r"staging-[0-9a-f]{32}", stage.name):
            _plain(stage)
            shutil.rmtree(stage)

    def copy_verified(self, source, target, identity, cancel):
        def copy_file(src, dest):
            if cancel and cancel.is_set():
                raise InterruptedError()
            return shutil.copy2(src, dest)
        shutil.copytree(_long(source), target, symlinks=True, copy_function=copy_file)
        self._check(target)
        if _digest(target, cancel) != identity:
            raise ValueError("复制期间文件已变化，操作已取消")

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

    @staticmethod
    def _same_title_update(new, live):
        # Compare declared Mod versions only. Game versions and file mtimes are
        # not Mod versions. A matching declaration protects even locally edited files.
        return (not new["disabled"] and not live["disabled"]
                and new["name"].casefold() == live["name"].casefold()
                and (not new["version"] or new["version"] != live["version"]))

    def can_update(self, src):
        try:
            self.check_owner()
            return self._same_title_update(self._check(Path(src)), self._check(self.slot))
        except (OSError, ET.ParseError, ValueError):
            return False

    def save(self, src, cancel=None, *, update_existing=False):
        src = Path(src).absolute()
        with _LOCK:
            self.check_owner()
            new, live = self._check(src), self._check(self.slot)
            if update_existing and not self._same_title_update(new, live):
                return False
            if new["disabled"] or live["disabled"]:
                raise ValueError("Cannot replace disabled package")
            coexist = bool(new["version"]) and new["version"] == live["version"]
            incoming = _digest(src, cancel)
            old = _digest(self.slot, cancel)
            if update_existing and incoming == old:
                return False
            self.prepare()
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
                shutil.copytree(_long(src), temp, copy_function=copy, symlinks=True)
                if _digest(temp, cancel) != incoming:
                    raise ValueError("Source changed during copy")
                if coexist:
                    temp.rename(dest)
                else:
                    # Preserve the actual previous content even without a declared version.
                    self.snapshot(self.slot, old, cancel)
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
            self.check_owner()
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
