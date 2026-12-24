"""Conservative residue review and recoverable removal, independent of the mod trash."""
from collections import defaultdict
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
from threading import Lock
from uuid import uuid4
from xml.etree import ElementTree

from backend.load_order.package_tokens import parse_package_token


def saved_tokens(context):
    """Read only an existing order. A missing profile must not be initialized by review."""
    path = Path(context.backup_dir) / "RimCrow_Active.rml"
    if not path.is_file():
        return []
    root = ElementTree.parse(path)
    if root.find("./meta/modIds") is None:
        raise ValueError("无法识别平台清单")
    return [item.text.strip() for item in root.findall("./meta/modIds/li") if item.text]


def _keys(pid, workshop, folder=""):
    package = parse_package_token(str(pid or "")).canonical_package_id
    if package:
        yield "pkg:" + package
    if workshop:
        yield "steam:" + str(workshop)
    if folder:
        yield "folder:" + folder.casefold()


def profile_references(profile_mgr):
    from backend.managers.mgr_mod_settings import ModSettingsManager

    refs = defaultdict(set)
    unreadable = []
    for profile in profile_mgr.get_all_profiles():
        label = profile.get("name") or profile["id"]
        try:
            context = profile_mgr.build_profile_context(profile["id"])
            active = saved_tokens(context)
            for token in active:
                for key in _keys(token, ""):
                    refs[key].add(label)
            for folder, candidates in ModSettingsManager._build_instance_candidates(context, active).items():
                for item in candidates:
                    if item.get("instance_exists") or item.get("is_active_package"):
                        for key in _keys(item["package_id"], item["workshop_id"], folder):
                            refs[key].add(label)
        except Exception:
            unreadable.append(label)
    return refs, unreadable


def _linked(s):
    return stat.S_ISLNK(s.st_mode) or (getattr(s, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _inventory(path):
    """Reject links, new installs and nested repositories before any copy or removal."""
    stack = [path]
    entries = []
    while stack:
        current = stack.pop()
        s = current.lstat()
        if _linked(s) or current.name.lower() in {".git", "about.xml", ".rimcrow-trash"}:
            raise ValueError("发现链接、已安装内容或受保护目录")
        directory = stat.S_ISDIR(s.st_mode)
        if not directory and not stat.S_ISREG(s.st_mode):
            raise ValueError("不支持的文件类型")
        if directory:
            stack.extend(sorted(current.iterdir()))
        entries.append((current, directory, s.st_size, s.st_mtime_ns, s.st_ino))
    return entries


def _stamp(entries):
    return hashlib.sha256(repr(entries).encode("utf-8", "surrogatepass")).hexdigest()


def annotate(overview, context, references, unreadable):
    counts = {"residue": 0, "reusable": 0, "unknown": 0}
    config = Path(context.game_config_path).resolve()
    roots = {Path(p).resolve() for p in overview["scan_roots"] if p}
    roots.discard(Path(context.game_dlc_path).resolve())
    for group in overview["groups"]:
        for item in group["items"]:
            folder = item.get("folder_name") or (item["name"] if item["type"] == "directory" else "")
            keys = _keys(group.get("package_id"), group.get("workshop_id"), folder)
            users = sorted(set().union(*(references.get(k, set()) for k in keys)))
            path = Path(item["path"])
            is_dir = item["type"] == "directory"
            category = "unknown"
            protected = bool(unreadable)
            if users or item.get("owner_status") in {"enabled", "disabled"}:
                category, protected = "reusable", True
            elif (group.get("package_id") or group.get("workshop_id")) and item.get("confidence") == "high":
                category = "residue"
            if not protected:
                try:
                    if path.parent.resolve() not in (roots if is_dir else {config}) or path.is_dir() != is_dir:
                        raise ValueError("文件不在当前扫描范围")
                    if not path.is_absolute() or path.resolve() != path or path in roots or path == config:
                        raise ValueError("路径已变化")
                    item["revision"] = _stamp(_inventory(path))
                except (OSError, RuntimeError, ValueError):
                    category, protected = "unknown", True
            item.update(category=category, protected=protected, referenced_by=users)
            counts[category] += 1
    overview["summary"].update(counts)
    overview["unreadable_profiles"] = unreadable
    return overview


def _digest(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


_archive_lock = Lock()


def archive(get_overview, backup_dir, selections, busy):
    """Use fresh server-side paths, verify the backup before touching originals."""
    if not isinstance(selections, list) or not selections:
        raise ValueError("没有选择清理项目")
    if not _archive_lock.acquire(blocking=False):
        raise ValueError("正在处理另一批残留")
    try:
        if busy():
            raise ValueError("请等待游戏退出和扫描完成")
        overview = get_overview()
        current = {row["id"]: row for group in overview["groups"] for row in group["items"]}
        entries = {}
        for request in selections:
            row = current.get(request.get("id"))
            if (not row or row.get("protected", True) or not row.get("revision")
                    or row["revision"] != request.get("revision") or row["category"] != request.get("category")):
                raise ValueError("项目已变化或仍在使用，请重新检查")
            source = Path(row["path"])
            if source in entries or any(source in path.parents or path in source.parents for path in entries):
                raise ValueError("选择中存在重复或嵌套路径")
            tree = _inventory(source)
            if _stamp(tree) != row["revision"]:
                raise ValueError("内容已变化，请重新检查")
            entries[source] = tree
        target = Path(backup_dir).resolve() / "Residue" / (datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid4().hex[:8])
        if any(source == target or source in target.parents for source in entries):
            raise ValueError("备份目录与清理目录重叠")
        target.mkdir(parents=True, exist_ok=False)
        manifest = []
        for index, (source, tree) in enumerate(entries.items()):
            dest = target / str(index) / source.name
            dest.parent.mkdir()
            for node, directory, *_ in tree:
                copy = dest / node.relative_to(source)
                if directory:
                    copy.mkdir()
                else:
                    shutil.copy2(node, copy, follow_symlinks=False)
                    if _linked(copy.lstat()) or _digest(node) != _digest(copy):
                        raise ValueError("残留备份校验失败")
            manifest.append({"original": str(source), "backup": str(dest.relative_to(target))})
        (target / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        if busy() or any(_inventory(src) != tree for src, tree in entries.items()):
            raise ValueError("游戏、扫描或文件状态变化，原件已保留")
        removed, failed = [], []
        for index, (source, tree) in enumerate(entries.items()):
            try:
                if busy() or _inventory(source) != tree:
                    raise ValueError("状态变化")
                dest = target / manifest[index]["backup"]
                for node, directory, *_ in reversed(tree):
                    if _linked(node.lstat()) or node.resolve() != node:
                        raise ValueError("路径变化")
                    if directory:
                        node.rmdir()
                    elif _digest(node) == _digest(dest / node.relative_to(source)):
                        node.unlink()
                    else:
                        raise ValueError("文件变化")
                removed.append(str(source))
            except (OSError, ValueError, RuntimeError):
                failed.append(str(source))
        return {"backup": str(target), "removed": removed, "failed": failed}
    finally:
        _archive_lock.release()
