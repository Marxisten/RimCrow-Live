"""Explicit local release selection. Steam files are inputs only.

The source tokens and pin records commit in the same atomic profile RML write.
Actual revisions live beside (never inside) the game's Mods directory.
"""
import hashlib
import os
import shutil
import time
import uuid
from contextlib import nullcontext
from pathlib import Path, PureWindowsPath
from xml.etree import ElementTree as ET

from lxml import etree

from backend.load_order.package_tokens import parse_package_token
from backend.managers.local_versions import LocalVersions, _ID, _LOCK, _digest, _plain
from backend.managers.mgr_load_order import _BACKUP_LOCK
from backend.utils.logger import logger
from backend.utils.tools import is_copy_stage

TAG = "rimCrowVersionLocks"
ACTIONS = {"lock", "update", "check", "repair", "stable", "restore", "rollback", "history", "unlock", "steam"}


class LockError(ValueError):
    pass


def _pid(value):
    return parse_package_token(value).canonical_package_id


def _child(root, label):
    if (not label or not isinstance(label, str) or label in {".", ".."} or ":" in label
            or label.rstrip(" .") != label or PureWindowsPath(label).name != label
            or Path(label).name != label or is_copy_stage(label)):
        raise LockError("无效的本地目录")
    return Path(root) / label


def _parse(root):
    records = {}
    for node in root.findall(TAG + "/li"):
        rec = dict(node.attrib)
        key = rec.get("id", "")
        if not key or _pid(key) != key or key in records or not _ID.fullmatch(rec.get("digest", "")):
            raise LockError("锁定记录无效，请从平台备份恢复清单")
        _child(".", rec.get("slot"))
        records[key] = rec
    return records


def read_locks(manager):
    path = getattr(manager, "platform_path", None)
    if not isinstance(path, Path) or not path.is_file():
        return {}
    with _BACKUP_LOCK:
        return _parse(ET.parse(path).getroot())


def _owner(manager):
    profile = os.path.normcase(str(manager.platform_path.resolve()))
    return "pin-" + hashlib.sha256(profile.encode()).hexdigest()[:32] + ".lock"


def _stamp(path):
    # Fast launch check for an absent/replaced folder, metadata or assembly change.
    # Deep checks hash *all* content on the background worker, not on list clicks.
    value = hashlib.sha256()
    _plain(path)
    for f in (path / "About/About.xml", path / "LoadFolders.xml"):
        if f.exists():
            _plain(f.parent)
            _plain(f)
            value.update(f.read_bytes())
    for entry in sorted(path.iterdir()):
        _plain(entry)
        if not entry.is_dir():
            continue
        sub = entry if entry.name.lower() == "assemblies" else entry / "Assemblies"
        if sub.is_dir():
            _plain(sub)
            for dll in sorted(sub.glob("*.dll")):
                _plain(dll)
                stat = dll.stat()
                value.update(f"{entry.name}/{dll.name}:{stat.st_size}:{stat.st_mtime_ns}".encode())
    return value.hexdigest()


def validate_sources(records, ids):
    for raw in ids:
        info = parse_package_token(raw)
        if info.canonical_package_id in records and info.source_preference == "steam":
            raise LockError(f"{info.canonical_package_id} 已锁定，请先在「版本锁定」中解锁")


def validate_launch(manager, ids):
    records = read_locks(manager)
    if not records:
        return
    validate_sources(records, ids)
    root = Path(manager.context.local_mods_path)
    for key in map(_pid, ids):
        rec = records.get(key)
        if not rec:
            continue
        try:
            _plain(root)
            slot = _child(root, rec["slot"])
            lib = LocalVersions(slot, key)
            if lib._check(slot)["disabled"] or _stamp(slot) != rec["stamp"]:
                raise ValueError("version mismatch")
            lib._guard()
            marker = lib.folder / _owner(manager)
            _plain(marker)
            if marker.read_text(encoding="ascii") != rec["digest"]:
                raise ValueError("pin mismatch")
        except (KeyError, OSError, ET.ParseError, ValueError) as exc:
            raise LockError(f"{key} 的锁定副本缺失或发生变化，请在「版本锁定」中核对或修复") from exc


def workshop_manifests(root):
    """Steam's item revision survives updates that leave About.xml unchanged."""
    if not root:
        return {}
    path = Path(root).parent.parent / "appworkshop_294100.acf"
    try:
        import vdf
        with path.open(encoding="utf-8-sig") as f:
            entries = vdf.load(f).get("AppWorkshop", {}).get("WorkshopItemsInstalled", {})
        return {str(k): str(row["manifest"]) for k, row in entries.items() if isinstance(row, dict) and row.get("manifest")}
    except (ImportError, OSError, ValueError, SyntaxError, AttributeError):
        return {}


def annotate(manager, mods, workshop, active_ids=()):
    records = read_locks(manager)
    if not records:
        return
    manifests = workshop_manifests(workshop)
    # Both live folders can be absent after a user removes an installation.
    # Keep an explicit missing entry so the verified snapshot can still be restored.
    known = {_pid(mod.get("package_id")) for mod in mods}
    for key in map(_pid, active_ids):
        if key in records and key not in known:
            mods.append(dict(package_id=key, name=records[key].get("name") or key, store="missing",
                             path=None, isMissing=True, state="missing"))
            known.add(key)
    for mod in mods:
        rec = records.get(_pid(mod.get("package_id")))
        if not rec:
            continue
        remote = mod.get("coexist_workshop_variant") or {}
        if mod.get("store") == "workshop":
            remote = mod
        revision = manifests.get(Path(remote.get("path") or "").name)
        changed = bool(revision and rec.get("manifest") and revision != rec["manifest"])
        mod["version_lock"] = {
            "digest": rec["digest"], "version": rec.get("version"), "at": rec.get("at"),
            "stable": rec.get("stable", ""), "previous": rec.get("previous", ""),
            "missing": mod.get("store") != "local" or Path(mod.get("path") or "").name != rec["slot"],
            "update": changed or rec.get("different") == "1" or (
                not (revision and rec.get("manifest")) and mod.get("coexist_sync_state") == "outdated"),
        }


def _remote(mod):
    return mod if mod.get("store") == "workshop" else mod.get("coexist_workshop_variant") or {}


def _dependencies(path, version):
    root = ET.parse(path / "About/About.xml").getroot()
    major = ".".join(str(version or "").split(".")[:2])
    table = next((node for node in root if node.tag.lower() == "moddependenciesbyversion"), None)
    entries = next((node for node in root if node.tag.lower() == "moddependencies"), ())
    if table is not None:
        entries = next((node for node in table if node.tag.lower() == "v" + major), entries)
    return {_pid(child.text) for li in entries for child in li
            if child.tag.lower() == "packageid" and child.text and _pid(child.text)}


def _active_dlls(path, version, active):
    """Only check Assembly folders that apply to this version and active set."""
    from backend.text_search.effective_files import _entry_is_active

    _plain(path)
    major = ".".join(str(version or "").split(".")[:2])
    roots = ["/", "Common", major]
    folders = path / "LoadFolders.xml"
    if folders.is_file():
        _plain(folders)
        root = ET.parse(folders).getroot()
        rules = next((n for n in root if n.tag.lower() == "v" + major), None)
        if rules is not None:
            tokens = set(active) | {k + "_steam" for k in active}
            dlc = {"core"} | {k.split(".")[-1] for k in active if k.startswith("ludeon.rimworld.")}
            roots = [n.text or "/" for n in rules if n.tag.lower() == "li" and _entry_is_active(n, tokens, dlc)]
    result = {}
    for relative in roots:
        folder = path
        for segment in relative.strip().replace("\\", "/").strip("/").split("/"):
            if segment:
                folder = _child(folder, segment)
                if not folder.is_dir():
                    break
                _plain(folder)
        folder = folder / "Assemblies"
        if folder.is_dir():
            _plain(folder)
            for dll in folder.glob("*.dll"):
                _plain(dll)
                result[dll.name.lower()] = dll.name
    return result


def _active_tokens(tree):
    columns = [tree.findall("./meta/modIds/li"), tree.findall("./modList/ids/li")]
    ids = [[str(n.text or "").strip().lower() for n in col] for col in columns]
    if not ids[0] or ids[0] != ids[1] or len(set(map(_pid, ids[0]))) != len(ids[0]):
        raise LockError("保存的清单有重复或不一致的包名，请先核对")
    return dict(zip(map(_pid, ids[0]), ids[0]))


def _slot(manager, rec, asset, key):
    root = Path(manager.context.local_mods_path)
    _plain(root)
    if rec:
        return _child(root, rec["slot"])
    if asset.get("store") == "local":
        p = Path(asset["path"])
        if p.parent != root:
            raise LockError("本地目录与当前环境不匹配")
        return _child(root, p.name)
    if asset.get("store") == "workshop":
        p = Path(asset["path"])
        if not p.name.isdigit():
            raise LockError("工坊编号无效")
        return _child(root, p.name)
    raise LockError("此来源不支持锁定")


def version_history(manager, key, mods):
    key = _pid(key)
    rec = read_locks(manager).get(key)
    asset = next((m for m in mods if _pid(m.get("package_id")) == key), {})
    lib = LocalVersions(_slot(manager, rec, asset, key), key)
    if not lib.snapshots.exists():
        return []
    lib._guard()
    _plain(lib.snapshots)
    result = []
    for path in lib.snapshots.iterdir():
        if not _ID.fullmatch(path.name):
            continue
        try:
            info = lib._check(path)
            result.append(dict(id=path.name, version=info["version"], modified=info["modified"],
                               current=bool(rec and path.name == rec["digest"])))
        except (OSError, ET.ParseError, ValueError):
            continue
    return sorted(result, key=lambda x: x["modified"], reverse=True)


def _restore_id(action, rec, target):
    identity = {"repair": rec.get("digest"), "restore": rec.get("stable"),
                "rollback": rec.get("previous"), "history": target}.get(action)
    if not isinstance(identity, str) or not _ID.fullmatch(identity):
        raise LockError("此项没有可用的历史版本")
    return identity


class VersionPlan:
    """A preview captures the profile revision, chosen paths and file digests server-side."""
    def __init__(self, manager, workshop, mods, action, pids, active_ids, *, target="",
                 cancel=None, progress=None, refresh=None, guard=None):
        if action not in ACTIONS or not pids or len(set(pids)) != len(pids):
            raise LockError("请选择版本操作和模组")
        self.mgr, self.workshop, self.action = manager, Path(workshop) if workshop else None, action
        self.target, self.cancel, self.progress, self.refresh, self.guard = target, cancel, progress, refresh, guard
        # A pending review must not keep the rest of a large mod library alive.
        wanted = set(pids)
        fields = ("store", "source", "path", "has_package_conflict", "disabled")
        self.assets = {}
        self.paths = {}
        for mod in mods:
            pid = _pid(mod.get("package_id"))
            if not mod.get("has_package_conflict") and not mod.get("disabled"):
                self.paths[pid] = (mod.get("path"), _remote(mod).get("path"))
            if pid in wanted:
                asset = {k: mod.get(k) for k in fields}
                remote = mod.get("coexist_workshop_variant")
                if remote:
                    asset["coexist_workshop_variant"] = {k: remote.get(k) for k in fields}
                self.assets[pid] = asset
        self.pids = pids
        self.owner = _owner(manager)
        self.original = manager.platform_path.read_bytes()
        self.tree = etree.fromstring(self.original, etree.XMLParser(resolve_entities=False, no_network=True))
        self.records = _parse(self.tree)
        self.tokens = _active_tokens(self.tree)
        if list(self.tokens.values()) != [str(v).strip().lower() for v in active_ids]:
            raise LockError("启用清单已变化，请先保存清单后重新检查")
        if not set(pids) <= self.tokens.keys():
            raise LockError("只能管理当前已启用的模组")
        if action == "history" and (len(pids) != 1 or not _ID.fullmatch(target)):
            raise LockError("历史版本无效")
        self.manifests = workshop_manifests(self.workshop)
        self.entries = {}
        self.done = False

    def _overlap(self, path, removed):
        """A formerly standalone dependency may be bundled again after rollback.

        Equal filenames are a reason to review, not proof of an incompatible pair.
        """
        version = self.mgr.context.game_version
        active = set(self.tokens)
        other_ids = active.intersection(removed)
        if not other_ids:
            return []
        mine = _active_dlls(path, version, active)
        overlaps = []
        for key in sorted(other_ids):
            if not mine or key not in self.paths:
                continue
            steam = parse_package_token(self.tokens[key]).source_preference == "steam"
            source = self.paths[key][1 if steam else 0]
            if not source:
                continue
            peer = Path(source)
            if peer.parent not in {self.workshop, Path(self.mgr.context.local_mods_path)}:
                continue
            try:
                if LocalVersions(peer, key)._check(peer)["disabled"]:
                    continue
                common = mine.keys() & _active_dlls(peer, version, active).keys()
            except (OSError, ValueError, ET.ParseError):
                continue
            if common:
                overlaps.append(dict(id=key, files=[mine[f] for f in sorted(common)]))
        return overlaps

    def _poll(self, index=0, key=""):
        if self.cancel and self.cancel.is_set():
            raise InterruptedError("操作已取消")
        if key and self.progress:
            self.progress(index, key)

    def _asset(self, key):
        asset = self.assets.get(key, {})
        if (asset.get("source") in {"core","dlc","tool"} or asset.get("has_package_conflict")
                or key.startswith(("ludeon.", "rimcrow.")) or key == "rmm.companion"):
            raise LockError("请排除本体、辅助模组和重复包名")
        return asset

    def _online(self, asset, lib):
        remote = _remote(asset)
        path = Path(remote.get("path") or "")
        if (not self.workshop or remote.get("store") != "workshop" or not path.name.isdigit()
                or path.parent != self.workshop or path == lib.slot or remote.get("disabled")):
            raise LockError("工坊副本不可用")
        _plain(self.workshop)
        if lib._check(path)["disabled"]:
            raise LockError("工坊副本不可用")
        return path

    def _entry(self, key, existing):
        action = self.action
        rec = self.records.get(key, {})
        asset = self._asset(key)
        if not rec and action not in {"lock", "history"}:
            raise LockError("尚未锁定")
        if rec and action == "lock":
            raise LockError("已经锁定")
        slot = _slot(self.mgr, rec, asset, key)
        lib = LocalVersions(slot, key)
        try:
            lib.check_owner(self.owner)
        except ValueError as exc:
            raise LockError("该副本由其他环境锁定，不能覆盖") from exc
        if key in existing and existing[key] != slot:
            raise LockError("发现重复包名或本地目录变化，请重新扫描")
        base = {"id": key, "eligible": True, "version": rec.get("version", ""),
                "added": [], "removed": [], "missing": [], "state": action,
                "previous": rec.get("digest","")[:10], "extraBytes": 0}
        entry = {"lib":lib, "row":base, "rec":rec.copy(), "incoming":None, "live":None, "online":None}
        if action in {"steam","unlock"}:
            if action == "steam":
                entry["online"] = self._online(asset, lib)
            return entry
        live_metrics = {}
        if slot.exists():
            info = lib._check(slot)
            if info["disabled"]:
                raise LockError("请先解除禁用")
            base["version"] = info["version"]
            entry["live"] = _digest(slot, self.cancel, metrics=live_metrics)
            entry["stamp"] = live_metrics["stamp"]
        elif not rec and asset.get("store") == "local":
            raise LockError("本地版本缺失，请重新扫描")
        drift = bool(rec and entry["live"] != rec.get("digest"))
        if drift and action not in {"repair", "check"}:
            raise LockError("本地文件有变化，请先核对并修复")
        if action == "check":
            try:
                lib._guard()
                _plain(lib.snapshots)
                if _digest(lib.snapshots / rec["digest"], self.cancel) != rec["digest"]:
                    raise ValueError("content mismatch")
                marker = lib.folder / self.owner
                _plain(marker)
                if marker.read_text(encoding="ascii") != rec["digest"]:
                    drift = True
            except InterruptedError:
                raise
            except (OSError, ValueError) as exc:
                raise LockError("锁定快照或标记缺失、损坏，请核对备份") from exc
            if drift or _stamp(slot) != rec.get("stamp"):
                base.update(state="drift", eligible=False)
                return entry
        if action == "stable":
            return entry
        from_steam = (parse_package_token(self.tokens[key]).source_preference == "steam"
                      or asset.get("store") == "workshop")
        new_metrics = {}
        if action in {"lock","check","update"}:
            if _remote(asset) or action == "update" or (action == "lock" and from_steam):
                try:
                    entry["online"] = self._online(asset, lib)
                except (OSError, ValueError, ET.ParseError):
                    if action == "update" or (action == "lock" and from_steam):
                        raise
            src = entry["online"] if (action != "lock" or from_steam) else slot
            if not src:
                base.update(state="offline", eligible=False)
                return entry
            if src == slot:
                incoming, new_metrics = entry["live"], live_metrics
            else:
                incoming = _digest(src, self.cancel, metrics=new_metrics)
        else:
            incoming = _restore_id(action, rec, self.target)
            lib._guard()
            _plain(lib.snapshots)
            src = lib.snapshots / incoming
            if _digest(src, self.cancel, metrics=new_metrics) != incoming:
                raise LockError("历史版本校验失败")
        info = lib._check(src)
        if info["disabled"]:
            raise LockError("候选副本已禁用")
        entry.update(incoming=incoming, src=src, name=info["name"])
        if entry["online"]:
            entry["manifest"] = self.manifests.get(entry["online"].name, "")
            entry["remote_digest"] = incoming if src == entry["online"] else _digest(entry["online"], self.cancel)
            entry["different"] = entry["remote_digest"] != incoming
        elif rec.get("upstream"):
            entry["different"] = rec["upstream"] != incoming
        same = entry["live"] == incoming
        base.update(next=info["version"], modified=info["modified"], digest=incoming[:10],
                    previous=(entry["live"] or "")[:10], fromSteam=src == entry["online"],
                    replace=not same and bool(entry["live"]), create=not bool(entry["live"]))
        if action == "check":
            base.update(state="same" if same else "update", eligible=False)
        elif same and action in {"update","restore","rollback"}:
            base.update(state="same", eligible=False)
        if base["eligible"]:
            # Each distinct snapshot is stored only once. A swap also needs a staged live copy.
            extra = 0 if same else new_metrics["size"]
            if not (lib.snapshots / incoming).exists():
                extra += new_metrics["size"]
            if entry["live"] and not same and not (lib.snapshots / entry["live"]).exists():
                extra += live_metrics["size"]
            base["extraBytes"] = extra
        if not same:
            version = self.mgr.context.game_version
            old = _dependencies(slot, version) if entry["live"] else set()
            deps = _dependencies(src, version)
            added = deps - old
            missing = added - self.tokens.keys()
            base.update(added=sorted(added), removed=sorted(old-deps), missing=sorted(missing))
            base["overlap"] = self._overlap(src, old - deps)
            if missing and action not in {"lock","repair"}:
                base.update(eligible=False,state="missing")
        return entry

    def inspect(self):
        if self.done or self.entries:
            raise LockError("请重新生成预览")
        if self.guard:
            self.guard()
        existing = LocalVersions.index(self.mgr.context.local_mods_path, self.cancel)
        result = []
        for i, key in enumerate(self.pids, 1):
            self._poll(i, key)
            try:
                item = self._entry(key, existing)
                self.entries[key] = item
                result.append(item["row"])
            except InterruptedError:
                raise
            except (ValueError, OSError, ET.ParseError) as exc:
                message = str(exc) if isinstance(exc, LockError) else "文件不可用、包名不符或目录为链接"
                result.append(dict(id=key, eligible=False, state="invalid", message=message))
        return result

    def _still_current(self):
        self._poll()
        if self.guard:
            self.guard()
        if self.mgr.platform_path.read_bytes() != self.original:
            raise LockError("清单在预览后发生变化，未应用本次操作")

    def _prepare(self, item):
        lib, key = item["lib"], item["lib"].pid
        lib.check_owner(self.owner)
        live, incoming = item["live"], item["incoming"]
        if self.action in {"steam", "unlock"}:
            if self.action == "steam":
                self._online(self._asset(key), lib)
            return
        if (_digest(lib.slot, self.cancel) if lib.slot.exists() else None) != live:
            raise LockError(f"{key} 的本地副本在预览后发生变化")
        if self.action == "stable":
            if _digest(lib.snapshots / live, self.cancel) != live:
                raise LockError("锁定快照不可用")
            return
        if not incoming or (item["src"] != lib.slot and _digest(item["src"], self.cancel) != incoming):
            raise LockError(f"{key} 的候选版本已变化，请重新预览")
        if live and live != incoming:
            lib.snapshot(lib.slot, live, self.cancel)
        archive = lib.snapshot(item["src"], incoming, self.cancel)
        if live != incoming:
            stage = lib.folder / ("staging-" + uuid.uuid4().hex)
            item["stage"] = stage
            lib.copy_verified(archive, stage, incoming, self.cancel)

    def _install(self, item):
        lib, rec = item["lib"], item["rec"]
        key = lib.pid
        lib.check_owner(self.owner)
        marker = lib.folder / self.owner
        item["marker"] = marker
        if marker.exists():
            _plain(marker)
            item["old_marker"] = marker.read_bytes()
        if self.action in {"unlock", "steam"}:
            marker.unlink(missing_ok=True)
            del self.records[key]
            return
        if self.action == "stable":
            rec["stable"] = rec["digest"]
            self.records[key] = rec
            return
        old, incoming = item["live"], item["incoming"]
        if "stage" in item:
            if old:
                saved = lib.folder / ("staging-" + uuid.uuid4().hex)
                lib.slot.rename(saved)
                item["saved"] = saved
            item["stage"].rename(lib.slot)
            item["installed"] = True
        current = lib.folder / "current"
        if current.exists():
            _plain(current)
            item["old_current"] = current.read_bytes()
        lib._mark(incoming)
        item["marked"] = True
        marker_temp = lib.folder / (uuid.uuid4().hex + ".tmp")
        try:
            marker_temp.write_text(incoming, encoding="ascii")
            marker_temp.replace(marker)
        finally:
            marker_temp.unlink(missing_ok=True)
        if old and old != incoming and self.action != "repair":
            rec["previous"] = old
        rec.update(id=key, name=item["name"], slot=lib.slot.name, digest=incoming, stamp=_stamp(lib.slot),
                   version=item["row"]["next"], at=str(int(time.time())),
                   manifest=item.get("manifest", rec.get("manifest", "")))
        if item.get("remote_digest"):
            rec["upstream"] = item["remote_digest"]
        if self.action != "repair":
            different = item.get("different", self.action in {"restore","rollback","history"})
            rec["different"] = "1" if different else "0"
        self.records[key] = rec

    @staticmethod
    def _undo(item):
        lib = item["lib"]
        if item.get("installed"):
            lib.slot.rename(item["stage"])
        if "saved" in item:
            item["saved"].rename(lib.slot)
        if item.get("marked"):
            if "old_current" in item:
                (lib.folder / "current").write_bytes(item["old_current"])
            else:
                (lib.folder / "current").unlink(missing_ok=True)
        if "marker" in item:
            if "old_marker" in item:
                item["marker"].write_bytes(item["old_marker"])
            else:
                item["marker"].unlink(missing_ok=True)

    def _write_order(self, choices):
        for column in ("./meta/modIds/li", "./modList/ids/li"):
            for node in self.tree.findall(column):
                key = _pid(node.text)
                if key not in choices:
                    continue
                if self.action == "steam":
                    node.text = key + "_steam" if self.entries[key]["lib"].slot.exists() else key
                elif self.action != "unlock":
                    node.text = key
        for node in self.tree.findall(TAG):
            self.tree.remove(node)
        if self.records:
            pins = etree.SubElement(self.tree, TAG)
            for key in sorted(self.records):
                etree.SubElement(pins, "li", **self.records[key])
        self.mgr._write_xml_tree_atomically(etree.ElementTree(self.tree), str(self.mgr.platform_path))

    def apply(self, selected=None, *, commit_scope=nullcontext):
        if self.done or self.action == "check":
            raise LockError("请重新预览")
        self.done = True
        allowed = {k for k, item in self.entries.items() if item["row"]["eligible"]}
        keys = allowed if selected is None else set(selected)
        if not keys or not keys <= allowed:
            raise LockError("请勾选可用的版本")
        entries = [item for key, item in self.entries.items() if key in keys]
        if len({item["lib"].slot for item in entries}) != len(entries):
            raise LockError("多个模组指向同一个本地目录")
        self._still_current()
        required = sum(item["row"]["extraBytes"] for item in entries)
        if required and shutil.disk_usage(self.mgr.context.local_mods_path).free < required:
            raise LockError("游戏磁盘可用空间不足，请减少勾选项或释放空间")
        changed, committed = [], False
        try:
            # Copy and verify outside the profile lock. No live folder changes in this phase.
            for i, item in enumerate(entries, 1):
                self._poll(i, item["lib"].pid)
                self._prepare(item)
            with _BACKUP_LOCK, _LOCK:
                self._still_current()
                paths = [item["lib"].slot for item in entries if "stage" in item]
                if not self.mgr._create_backup(str(self.mgr.platform_path)):
                    raise LockError("清单备份失败，已保留当前版本")
                wrote = False
                try:
                    # Retain the original directories until SQLite has committed, too.
                    with commit_scope():
                        for item in entries:
                            self._poll()
                            lib = item["lib"]
                            if self.action not in {"unlock", "steam"}:
                                stamp = _digest(lib.slot, self.cancel, metadata_only=True) if lib.slot.exists() else None
                                if stamp != item.get("stamp"):
                                    raise LockError(f"{lib.pid} 的本地副本在复制期间发生变化")
                            changed.append(item)
                            self._install(item)
                        if paths and self.refresh:
                            self.refresh(paths)
                        self._still_current()
                        self._write_order(keys)
                        wrote = True
                    committed = True
                except Exception:
                    recovery_failed = False
                    for item in reversed(changed):
                        try:
                            self._undo(item)
                        except (OSError, ValueError):
                            recovery_failed = True
                            logger.exception("无法自动还原模组，保留快照 %s", item["lib"].pid)
                    if wrote:
                        original = self.mgr.platform_path
                        tmp = original.with_name("." + uuid.uuid4().hex + ".tmp")
                        try:
                            tmp.write_bytes(self.original)
                            tmp.replace(original)
                        finally:
                            tmp.unlink(missing_ok=True)
                    if recovery_failed:
                        raise LockError("个别文件被占用，自动还原不完整。请关闭占用程序并核对历史快照")
                    raise
            return len(entries)
        finally:
            for item in entries:
                for key in (("stage","saved") if committed else ("stage",)):
                    if key in item:
                        try:
                            item["lib"].discard_stage(item[key])
                        except OSError:
                            logger.warning("保留未清理的临时版本目录 %s", item[key])
