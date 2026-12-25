"""Read the optional local Dubs bridge. No game/system logs or arbitrary input paths."""
from collections import defaultdict
from functools import lru_cache
import json
import math
from pathlib import Path
import re
import struct
import zlib

from .performance_sampler import _safe

_HEADER = struct.Struct("<4sIqiiH")
_SEGMENT = re.compile(r"([0-9]{17}-[0-9]{1,12})-[0-9]{6}\.rcp")
_SESSION = re.compile(r"[0-9]{17}-[0-9]{1,12}")
_AREAS = {"tick", "draw", "update", "gui", "patch", "other"}
_STATES = {"ready", "closed", "select", "waiting", "active", "paused", "missing", "unsupported", "ended"}
_MIB = 1024 * 1024


def _int(value, limit=2**53-1):
    return type(value) is int and 0 <= value <= limit


def _text(value, limit):
    return isinstance(value, str) and len(value) <= limit and not any(ord(c) < 32 for c in value)


def _live(folder):
    try:
        path = _safe(folder, "bridge.rcstate")
        if not path.is_file() or path.stat().st_size > 4096:
            return {}
        magic, _, content = path.read_bytes().partition(b"\n")
        if magic.rstrip(b"\r") != b"RCD1":
            return {}
        item = json.loads(content)
        if (_SESSION.fullmatch(item["session"]) and _int(item["at"]) and item["state"] in _STATES
                and item["area"] in _AREAS | {""} and _text(item["page"], 128)):
            return {k: item[k] for k in ("session", "at", "state", "area", "page")}
    except (KeyError, OSError, TypeError, ValueError, RecursionError):
        pass
    return {}


@lru_cache(maxsize=40)
def _index(file, size, mtime):
    """A writer can still be filling the last block. Never consume an incomplete sample."""
    items = []
    with file.open("rb") as stream:
        while len(items) < 60 and stream.tell() + _HEADER.size <= size:
            raw = stream.read(_HEADER.size)
            if len(raw) != _HEADER.size:
                break
            magic, length, at, peak, clicks, n = _HEADER.unpack(raw)
            if (magic != b"RCD1" or not 1 <= length <= 2*_MIB or not 1 <= n <= 512 or
                    not _int(at) or not _int(peak) or not _int(clicks, 240) or
                    stream.tell() + n + length > size):
                break
            title = stream.read(n).decode("utf8")
            area, sep, name = title.partition("\t")
            if not sep or area not in _AREAS or not name or not _text(name, 128):
                break
            items.append((at, peak, clicks, title, file, stream.tell(), length, mtime))
            stream.seek(length, 1)
    return items


def _validated(data, title, at):
    if not isinstance(data, dict) or title != data.get("area", "") + "\t" + data.get("page", ""):
        raise ValueError("page")
    keys = data["entries"]
    frames = data["frames"]
    if (not isinstance(keys, list) or len(keys) > 1024 or not isinstance(frames, list)
            or not 1 <= len(frames) <= 240):
        raise ValueError("capacity")
    for row in keys:
        if not isinstance(row, list) or len(row) not in (6,8) or not all(_text(v, 200) for v in row):
            raise ValueError("entry")
    for frame in frames:
        if not isinstance(frame, list) or len(frame) != 5:
            raise ValueError("frame")
        ts, root, cycle, click, values = frame
        if not (_int(ts) and _int(root) and _int(cycle) and _text(click, 300)
                and isinstance(values, list) and len(values) <= 768 and len(values) % 4 == 0):
            raise ValueError("frame shape")
        for i in range(0, len(values), 4):
            idx, total, calls, own = values[i:i+4]
            if not (_int(idx, len(keys)-1) and _int(total) and _int(calls) and _int(own, total)):
                raise ValueError("counter")
    if at != frames[-1][0] or not _int(data["lost"]) or not _int(data["omitted"]):
        raise ValueError("time")
    native = data["native"]
    if not isinstance(native, list) or len(native) > 512:
        raise ValueError("native")
    for row in native:
        if not (isinstance(row, list) and len(row) == 8 and _int(row[0],len(keys)-1)
                and all(type(x) in (int,float) and 0 <= x <= 2**53-1 and math.isfinite(x) for x in row)):
            raise ValueError("stat")
    return {k: data[k] for k in ("area", "page", "entries", "frames", "native", "lost", "omitted")}


@lru_cache(maxsize=10)
def _block(item):
    at, _, _, title, file, offset, length, _ = item
    _safe(file.parent, file.name)
    with file.open("rb") as stream:
        stream.seek(offset)
        zipped = stream.read(length)
    decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
    raw = decoder.decompress(zipped, 6 * _MIB)
    if not decoder.eof or decoder.unused_data:
        raise ValueError("gzip")
    return _validated(json.loads(raw), title, at)


def read_profile(root, session="", until=0, seconds=5, page="", after=0):
    """Use a page and time cursor, never mix Dubs Tick cycles and Update frames."""
    if not isinstance(session, str) or (session and not _SESSION.fullmatch(session)):
        raise ValueError("session")
    if not (_int(until) and _int(after) and _int(seconds, 15) and seconds and isinstance(page, str) and len(page) <= 150):
        raise ValueError("bounds")
    folder = _safe(Path(root), "RimCrowProfiler")
    files = defaultdict(list)
    if folder.is_dir():
        for file in folder.iterdir():
            match = _SEGMENT.fullmatch(file.name)
            if match and not file.is_symlink() and file.is_file():
                files[match[1]].append(file)
    if session and session not in files:
        raise ValueError("expired")
    sessions = sorted(files, reverse=True)[:16]
    session = session or next(iter(sessions), "")
    result = dict(live=_live(folder), sessions=sessions, session=session, pages=[], page="", timeline=[],
                  blocks=[], window=[], skipped=0, limited=False)
    groups = defaultdict(list)
    for file in sorted(files.get(session, []))[-16:]:
        try:
            stat = _safe(folder, file.name).stat()
            if stat.st_size > 8 * _MIB:
                continue
            for item in _index(file, stat.st_size, stat.st_mtime_ns):
                groups[item[3]].append(item)
        except (OSError, ValueError):
            result["skipped"] += 1
    if not groups:
        return result
    for group in groups.values():
        group.sort(key=lambda i: i[0])
    result["pages"] = [{"id": k, "count": len(v), "last": v[-1][0]} for k, v in groups.items()]
    page = page or max(groups, key=lambda k: groups[k][-1][0])
    if page not in groups:
        raise ValueError("expired page")
    result["page"] = page
    result["timeline"] = [i[:3] for i in groups[page]]
    stop = until or groups[page][-1][0]
    selected = [i for i in groups[page] if stop-1000*seconds < i[0] <= stop]
    # Bound both CPU and pywebview serialization work in very large libraries.
    counters = 0
    for item in reversed(selected[-20:]):
        try:
            block = _block(item)
            counters += sum(len(f[4]) for f in block["frames"])
            if counters > 500000 and result["window"]:
                result["limited"] = True
                break
            result["window"].insert(0, item[0])
            if item[0] > after:
                result["blocks"].insert(0, block)
        except (OSError, KeyError, TypeError, ValueError, OverflowError, RecursionError, zlib.error):
            result["skipped"] += 1
    return result
