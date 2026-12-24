"""Corroborate XML inheritance errors locally. A prelaunch list is not a runtime trace."""
import os
import re
import time
from datetime import datetime
from pathlib import Path

from lxml import etree

_CORE = "ludeon.rimworld"
_VERSION = re.compile(r"\d+\.\d+")
_STAMP = re.compile(rb"^(\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d(?:\.\d+)?)\s+", re.M)
_MAX_FILE = 2 * 1024 * 1024


def _inventory(context):
    from backend.database.dao import ModDAO
    return ModDAO.get_profile_mods(context)


def _xml(data):
    return etree.fromstring(data, parser=etree.XMLParser(resolve_entities=False, no_network=True))


def _snapshot(context, filepath):
    backup = Path(context.backup_dir) / "Latest_ModList.rml"
    with Path(filepath).open("rb") as stream:
        stamp = _STAMP.search(stream.read(65536))
    if not stamp:
        return {}, []
    start = datetime.fromisoformat(stamp[1].decode("ascii"))
    with backup.open("rb") as stream:
        saved = datetime.fromtimestamp(os.fstat(stream.fileno()).st_mtime)
        # Compare with session start, never the end of a possibly still-growing log.
        if not 0 <= (start - saved).total_seconds() <= 3600:
            return {}, []
        data = stream.read(_MAX_FILE + 1)
    if len(data) > _MAX_FILE:
        return {}, []
    root = _xml(data)
    version = _VERSION.match(root.findtext("meta/gameVersion") or "")
    current = _VERSION.match(str(context.game_version))
    if not version or not current or current[0] != version[0]:
        return {}, []
    tokens = [(li.text or "").strip().lower() for li in root.findall("modList/ids/li")]
    if not tokens or len(tokens) > 4096:
        return {}, []
    ids = [re.sub("_(steam|local)$", "", token) for token in tokens]
    if ids.count(_CORE) != 1:
        return {}, []
    seen = set()
    duplicates = set()
    for pid in ids:
        if pid in seen:
            duplicates.add(pid)
        seen.add(pid)
    records = {row["package_id"].lower(): row for row in _inventory(context)}
    assets = []
    for i, (pid, token) in enumerate(zip(ids, tokens), 1):
        row = records.get(pid)
        if not row or pid in duplicates or row.get("has_package_conflict"):
            continue
        if token.endswith("_steam"):
            row = row.get("coexist_workshop_variant") or row
            if row.get("store") != "workshop":
                continue
        if token.endswith("_local") and row.get("store") == "workshop":
            continue
        path = Path(row.get("path") or "")
        if (not path.is_absolute() or str(path).startswith(("\\\\", "//"))
                or row.get("disabled") or row.get("state", "present") != "present"):
            continue
        assets.append(dict(position=i, package_id=pid, name=str(row.get("name") or pid)[:128],
                           workshop_id=str(row.get("workshop_id") or ""), path=path))
    return dict(order_source=backup.name, order_time=saved.isoformat(timespec="seconds"),
                log_start=start.isoformat(timespec="seconds"), version=version[0],
                core_position=ids.index(_CORE) + 1), assets


def snapshot_assets(context, filepath):
    """Internal only. Paths come from the profile inventory, never from log messages."""
    try:
        return _snapshot(context, filepath)
    except Exception:
        # Evidence is optional, including when a profile/database is not available.
        return {}, []


def _folders(path, version):
    plan = path / "LoadFolders.xml"
    if not plan.exists():
        return [path / version / "Defs", path / "Defs"]
    with plan.open("rb") as stream:
        data = stream.read(65537)
    if len(data) > 65536:
        return []
    folders = []
    for li in _xml(data).findall(f"v{version}/li"):
        folder = (li.text or "").strip()
        if not li.attrib and folder in {"/", version, "Common"}:
            folders.append((path if folder == "/" else path / folder) / "Defs")
    return folders


def _files(folder, deadline):
    pending = [folder]
    while pending and time.monotonic() < deadline:
        base = pending.pop()
        if not base.is_dir() or base.is_symlink() or (hasattr(base, "is_junction") and base.is_junction()):
            continue
        with os.scandir(base) as entries:
            for entry in entries:
                if time.monotonic() >= deadline:
                    return
                if entry.is_dir(follow_symlinks=False):
                    pending.append(Path(entry.path))
                elif entry.name.lower().endswith(".xml") and entry.is_file(follow_symlinks=False):
                    yield entry


def resolve_def_evidence(context, filepath, candidates, *, snapshot=None):
    """Return only positive XML matches. Never claim absent definitions from a partial scan."""
    wanted = {}
    for row in candidates[:4]:
        name, parent = row.get("def_name"), row.get("parent")
        if all(isinstance(s, str) and re.fullmatch(r"[\w.-]{1,160}", s) for s in (name, parent)):
            wanted[name] = parent
    if not wanted:
        return {}
    order, assets = snapshot if snapshot is not None else snapshot_assets(context, filepath)
    if not assets:
        return {}
    parents = set(wanted.values())
    needles = [s.encode() for s in wanted]
    core_needles = [s.encode() for s in parents]
    core_parents, ambiguous, matches = set(), set(), {}
    remaining, files = 80 * 1024 * 1024, 6500
    deadline = time.monotonic() + 1.5
    # Core first, then RML order. Stop at the bounded lookup budget.
    for asset in sorted(assets, key=lambda a: a["package_id"] != _CORE):
        if time.monotonic() >= deadline or files <= 0 or remaining <= 0:
            break
        core = asset["package_id"] == _CORE
        try:
            for folder in _folders(asset["path"], order["version"]):
                if not folder.is_dir() or not folder.resolve().is_relative_to(asset["path"].resolve()):
                    continue
                for entry in _files(folder, deadline):
                    files -= 1
                    if files < 0 or remaining <= 0:
                        break
                    size = entry.stat(follow_symlinks=False).st_size
                    if size > min(_MAX_FILE, remaining):
                        continue
                    with open(entry.path, "rb") as stream:
                        data = stream.read(size)
                    remaining -= len(data)
                    if not any(n in data for n in (core_needles if core else needles)):
                        continue
                    try:
                        root = _xml(data)
                    except etree.XMLSyntaxError:
                        continue
                    if root.tag != "Defs":
                        continue
                    for node in root:
                        if core:
                            if node.get("Name") in parents:
                                core_parents.add(node.get("Name"))
                            continue
                        name = (node.findtext("defName") or "").strip()
                        if name not in wanted or node.get("ParentName") != wanted[name]:
                            continue
                        if name in matches and matches[name]["package_id"] != asset["package_id"]:
                            ambiguous.add(name)
                        matches[name] = {**order, "parent": wanted[name], "position": asset["position"],
                                         "package_id": asset["package_id"], "name": asset["name"]}
                        if asset["workshop_id"].isdigit():
                            matches[name]["workshop_id"] = asset["workshop_id"]
                        if wanted[name] in core_parents:
                            matches[name]["parent_in_core"] = True
        except (OSError, ValueError, etree.XMLSyntaxError):
            continue
    return {name: item for name, item in matches.items() if name not in ambiguous}
