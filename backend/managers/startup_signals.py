"""Bounded fallback for old Waylith launches. Time between messages is never Mod time."""
from __future__ import annotations

from collections import Counter
from datetime import datetime
from functools import lru_cache
from pathlib import Path
import re

from .startup_tracking import safe

_STARTED = re.compile(rb"(?m)^Started:\s*([\d-]{10} [\d:.]{8,15})(?:\s*([+-]\d\d:\d\d|Z))?")
_ERRORS = re.compile(r"Could not resolve cross-reference: No ([\w.]+) named ([\w.-]{1,80}) found to give to ([\w.]+)")
_XML = re.compile(r"Exception loading def from file ([^\\/:<>\r\n]{1,105}\.xml):")
_PATCHES = re.compile(r"\[XML Extensions\] ([\d,]+) total patch operations run in ([\d,]+)ms, ([\d,]+) failed")
_CTOR = re.compile(r"Error in static constructor of ([\w.]+)")
_WORKSHOP = re.compile(rb"[\\/]294100[\\/](\d{5,14})[\\/]")
_LIMIT = 96 * 1024 * 1024


def header(path):
    with path.open("rb") as f:
        hit = _STARTED.search(f.read(2048))
    if hit:
        return round(datetime.fromisoformat(b"".join(hit.groups(b"")).decode()).timestamp() * 1000)
    return None


def process_start(root, status):
    """A new launch request is a lower bound even while Player.log still belongs to yesterday."""
    requested = (status.get("requested_at") or 0) / 1000
    try:
        started = (header(safe(root, root / "Logs" / "Player.log")) or 0) / 1000
    except (OSError, ValueError, RuntimeError, OverflowError):
        started = 0
    return max(started, requested) or (status.get("started_at") or 0) / 1000


def headers(root, archives=()):
    result = {}
    sources = []
    for name in ("Player.log", "Player-prev.log"):
        for part in [root / "Logs" / name, root / name]:
            try:
                if safe(root, part).is_file():
                    sources.append(part)
                    break
            except (OSError, RuntimeError, ValueError):
                continue
    sources.extend(Path(p) for p in archives[:12])
    for path in sources:
        try:
            if not path.is_symlink() and (start := header(path)):
                result.setdefault(start, path)
        except (ValueError, OSError, OverflowError):
            pass
    return result


def signals(path, started):
    try:
        stat = path.stat()
        return _scan(path, started, stat.st_size, stat.st_mtime_ns)
    except (ValueError, OSError, OverflowError):
        return {}


@lru_cache(maxsize=20)
def _scan(path, started, size, modified):
    result = {}
    groups, errors, xml_classes = {}, {}, {}
    xml_names = Counter()
    xml_sources = {}
    group = filename = None
    lookup_patch = False
    with path.open("rb") as f:
        hit = _STARTED.search(f.read(2048))
        if not hit:
            return result
        tz = datetime.fromisoformat(b"".join(hit.groups(b"")).decode()).tzinfo
        f.seek(0)
        lineno = read = 0
        while read < _LIMIT and lineno < 1_000_000:
            raw = f.readline(65536)
            if not raw:
                break
            read += len(raw)
            lineno += 1
            if len(raw) == 65536 and not raw.endswith(b"\n"):
                while read < _LIMIT and raw and not raw.endswith(b"\n"):
                    raw = f.readline(65536)
                    read += len(raw)
                continue
            if raw[:2] != b"20" or raw[4:5] != b"-":
                if group is not None and raw.startswith(b"[File: "):
                    group["files"] += 1
                    if xml_names and group["count"] == 1:
                        name = raw.rstrip(b"\r\n]").replace(b"\\", b"/").rsplit(b"/", 1)[-1].decode("utf8", "replace")
                        if name in xml_names:
                            candidate = _WORKSHOP.search(raw)
                            xml_sources.setdefault(name, set()).add(candidate[1].decode() if candidate else "")
                elif filename and b".LoadDataFromXmlCustom(" in raw:
                    kind = raw.split(b".LoadDataFromXmlCustom(", 1)[0].split()[-1].decode("utf8", "replace")
                    xml_classes.setdefault(kind, set()).add(filename)
                elif lookup_patch and raw.lower().startswith(b"file:"):
                    workshop = _WORKSHOP.search(raw)
                    if workshop:
                        key = workshop[1].decode()
                        errors.setdefault("patch:" + key, dict(kind="patch", key=key, line=lineno-1))
                    lookup_patch = False
                continue
            # Ignore high-volume traces and compile timings. Stop at the first menu.
            group = filename = None
            lookup_patch = False
            if not (b"ERROR" in raw or b"[XML Extensions]" in raw or b"[WPP]" in raw):
                continue
            try:
                ts = datetime.fromisoformat(raw[:23].decode("ascii")).replace(tzinfo=tz)
                ms = round(ts.timestamp() * 1000) - started
            except (ValueError, OverflowError):
                continue
            if not 0 <= ms <= 86400000:
                continue
            line = raw[23:1600].decode("utf-8", "replace")
            if "[WPP]" in line and "메인 메뉴에서 준비를 마쳤" in line:
                result.update(ready_ms=ms, ready_line=lineno)
                break
            if hit := _PATCHES.search(line):
                count, duration, failed = (int(i.replace(",", "")) for i in hit.groups())
                result.update(patch_ms=duration, patch_count=count, patch_failed=failed, patch_line=lineno)
            if "ERROR" not in line:
                continue
            if (hit := _ERRORS.search(line)) and len(groups) < 2048:
                group = groups.setdefault(hit.groups(), dict(first=ms, line=lineno, count=0, files=0))
                group["count"] += 1
                group["files"] = 0
                group.update(last=ms, end_line=lineno)
            elif (hit := _XML.search(line)) and len(xml_names) < 2048:
                filename = hit[1]
                xml_names[filename] += 1
            elif (hit := _CTOR.search(line)) and len(errors) < 128:
                key = hit[1].split(".")[0][:90]
                errors.setdefault("ctor:"+key, dict(kind="ctor",key=key,line=lineno))
            elif "Patch operation " in line and "failed" in line and len(errors) < 128:
                lookup_patch = True
        else:
            result["limited"] = True
    repeated = [(key, val) for key, val in groups.items() if val["count"] > 1]
    if repeated:
        key, row = max(repeated, key=lambda pair: pair[1]["last"]-pair[1]["first"])
        linked = xml_classes.get(key[2], set())
        name = next(iter(linked)) if len(linked) == 1 else ""
        sources = xml_sources.get(name, set())
        if name and xml_names[name] == row["count"] and len(sources) == 1 and "" not in sources:
            result["xml_workshop"] = next(iter(sources))
        result["repeat"] = dict(row, key=" ".join(key), span_ms=row["last"]-row["first"],
                                xml=name if xml_names[name] == row["count"] else "")
    result["errors"] = list(errors.values())
    return result


@lru_cache(maxsize=20)
def _ready(path, started, size, modified):
    """Locate the single marker in unselected archives without parsing historical errors."""
    marker = "메인 메뉴에서 준비를 마쳤".encode()
    with path.open("rb") as f:
        data = b""
        for index in range(_LIMIT // 1048576):
            block = f.read(1048576)
            if not block:
                break
            data = data[-2048:] + block
            if index == 0:
                match = _STARTED.search(data[:2048])
                if not match:
                    return None
                tz = datetime.fromisoformat(b"".join(match.groups(b"")).decode()).tzinfo
            at = data.find(marker)
            if at >= 0:
                begin = data.rfind(b"\n", 0, at) + 1
                if b"[WPP]" in data[begin:at]:
                    t = datetime.fromisoformat(data[begin:begin+23].decode("ascii")).replace(tzinfo=tz)
                    ms = round(t.timestamp()*1000) - started
                    return ms if 0 < ms <= 86400000 else None
    return None


def ready_time(path, started):
    try:
        stat = path.stat()
        return _ready(path, started, stat.st_size, stat.st_mtime_ns)
    except (OSError, OverflowError, ValueError):
        return None
