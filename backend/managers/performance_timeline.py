"""Read-only, per-view index of clocked Player / Companion events and optional frame samples.

Times are wall-clock milliseconds in the *log's* timezone, represented as naive UTC for
the JS chart. No inference of frame time from silence, log volume or memory changes.
"""
from array import array
from collections import defaultdict
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import threading
import uuid

from backend.utils.player_log import PLAYER_HEADER, PLAYER_LEVELS


class SourceChanged(Exception):
    """A previously displayed point must never be located in a different run."""


_LIMIT = 900
_HEADER = re.compile(rb"(?m)^Started:\s*(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3})")
_PID = re.compile(rb"(?m)^Process:\s*pid (\d{1,12})\b")
_MEMORY = re.compile(r"\+([\d,]+)MB\s*→\s*Private\s*([\d,]+)MB")
_COMMIT = re.compile(r"남은 커밋\s*([\d,]+)MB")
_HANG = re.compile(r"메인 스레드\s+(응답 없음|여전히 응답 없음|다시 돎\s*·\s*응답 없던 시간)\s*([\d.]+)초")
_MOVED = re.compile(r"\bmoved\s+([\d.]+)\s+(KiB|MiB|GiB) of textures out", re.I)
_UI = re.compile(r"\b(?:ImGuiVulkanRenderer\.(?:UpdateTexture|ProcessTextureUpdates)|"
                 r"MainTabWindow_\w+\.DoWindowContents|ArchitectIconsMod\.DoArchitectButton|"
                 r"Selector\.Select|InspectPaneUtility\.|GizmoGridDrawer\.|DesignatorManager\.Select)")
_CLOCK = re.compile(r"^\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d(?:\.\d+)?")


def _clock(value):
    match = _CLOCK.match(str(value)[:40])
    if not match:
        raise ValueError("clock")
    dt = datetime.fromisoformat(match.group()[:23]).replace(tzinfo=timezone.utc)
    return int(dt.timestamp()) * 1000 + dt.microsecond // 1000


def recording_key(path):
    """Waylith session identity. It survives Player-prev rotation and RimCrow snapshots."""
    if not Path(path).name.lower().startswith("player"):
        return ""
    with open(path, "rb") as f:
        header = f.read(1024)
    date, pid = _HEADER.search(header), _PID.search(header)
    if not date or not pid:
        return ""
    return re.sub(rb"\D", b"", date[1]).decode("ascii") + "-" + pid[1].decode("ascii")


def recording_path(path):
    path = Path(path)
    key = recording_key(path)
    if not key:
        return None
    folder = path.parent / "RimCrowTiming"
    dest = folder / (key + ".jsonl")
    if path.parent.parent.name == "game-log-history":
        folder = path.parent
        dest = folder / "timing.jsonl"
    if folder.is_symlink() or dest.is_symlink() or not dest.is_file():
        return None
    if folder.resolve().parent != path.parent.resolve() and folder != path.parent:
        return None
    return dest


def _parse(raw):
    try:
        if raw.startswith(b"\xef\xbb\xbf"):
            raw = raw[3:]
        if raw.startswith(b"{"):
            obj = json.loads(raw)
            if not isinstance(obj, dict):
                return None
            return (_clock(obj.get("timestamp")), str(obj.get("level", "INFO")).upper(),
                    str(obj.get("message", "")), str(obj.get("details", ""))[:3072])
        if not raw[:1].isdigit():
            return None
        text = raw.decode("utf-8", errors="replace").rstrip()
        h = PLAYER_HEADER.match(text)
        if h:
            return _clock(h["timestamp"]), h["level"], text[h.end():], ""
    except (ValueError, OverflowError, OSError, RecursionError):
        pass
    return None


def _events(stream, start, stop, line_no, *, sample=False):
    """Lines and byte offsets stay physical even for oversized stacks or broken JSON."""
    stream.seek(start)
    pos = start
    while pos < stop:
        raw = stream.readline(min(stop - pos, 65536))
        if not raw:
            raise SourceChanged()
        line_no += 1
        offset = pos
        pos += len(raw)
        chunk = raw
        while pos < stop and not chunk.endswith(b"\n"):
            chunk = stream.readline(min(stop - pos, 65536))
            if not chunk:
                raise SourceChanged()
            pos += len(chunk)
        if sample and pos == stop and not chunk.endswith(b"\n"):
            return
        yield line_no, offset, raw, pos


def _kind(message, level, details):
    if "[Vulkan] Memory refused" in message:
        return "gpuFallback"
    if "[TextureResidency]" in message:
        if "ImGuiVulkanRenderer." in details:
            return "uiTexture"
        if "PawnRenderer." in details:
            return "pawnTexture"
        return "texture"
    if "[WPP]" in message:
        if _MEMORY.search(message):
            return "memory"
        if _HANG.search(message):
            return "stall"
    if "ArchitectIcons ::" in message or _UI.search(details):
        return "ui"
    return {"WARNING": "warning", "ERROR": "error"}.get(level, "log")


def _frame(raw):
    """Only accept our bounded schema. The sampler never copies UI text or pawn names."""
    try:
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get("kind") not in ("frame", "click"):
            return
        ms = float(data["ms"])
        if not 0 < ms <= 3600000:
            return
        tag = str(data.get("target", ""))[:180]
        if not re.fullmatch(r"[\w\-.+ /:]*", tag):
            tag = ""
        return (_clock(data["time"]), data["kind"], round(ms, 2), tag)
    except (ValueError, TypeError, KeyError, RecursionError, OverflowError, OSError):
        return


def _fingerprint(stream, size):
    info = os.fstat(stream.fileno())
    if info.st_size < size:
        return None
    stream.seek(0)
    prefix = stream.read(min(512, size))
    stream.seek(max(0, size - 256))
    return info.st_dev, info.st_ino, prefix, stream.read(min(256, size))


class _File:
    """Incremental file cursor with replacement and truncate/rewrite detection."""

    def __init__(self):
        self.size = self.lines = self.mtime = 0
        self.stamp = None
        self.incomplete = False

    def valid(self, stream):
        info = os.fstat(stream.fileno())
        if not self.stamp:
            return True
        if self.size == info.st_size and self.mtime != info.st_mtime_ns:
            return False
        if self.incomplete and self.size != info.st_size:
            return False
        return _fingerprint(stream, self.size) == self.stamp

    def append(self, stream, *, sample=False):
        info = os.fstat(stream.fileno())
        stop = info.st_size
        for line, offset, raw, after in _events(stream, self.size, stop, self.lines, sample=sample):
            self.size, self.lines = after, line
            yield line, offset, raw
        self.mtime = info.st_mtime_ns
        self.stamp = _fingerprint(stream, self.size)
        if self.stamp is None:
            raise SourceChanged()
        self.incomplete = not sample and bool(self.size and not self.stamp[-1].endswith(b"\n"))


class PerformanceTimeline:
    """One bounded index per log manager, created on first request and never polled in the background."""

    def __init__(self):
        self.lock = threading.Lock()
        self._reset(None)

    def _reset(self, path):
        self.path = path
        self.session = uuid.uuid4().hex
        self.log, self.frames = _File(), _File()
        self.peer = None
        self.first = self.last = self.latest_game = 0
        self.series = defaultdict(list)
        self.open_stall = None
        self.index = array("q")
        self.timed = 0
        self.truncated = False
        self._last_header = None
        self._ui_marked = False

    def _time(self, at):
        self.first = min(self.first or at, at)
        self.last = max(self.last, at)

    def _add(self, key, at, value, line, *meta):
        points = self.series[key]
        if key in ("errors", "warnings", "ui") and points and points[-1][0] // 1000 == at // 1000:
            points[-1][1] += value
        else:
            points.append([at, value, line, *meta])
        # Bound even a pathological multi-day log. Retain one extremum per adjacent pair.
        if len(points) >= 65536:
            points[:] = [self._extreme(key, p, q) for p, q in zip(points[::2], points[1::2])]
            self.truncated = True

    @staticmethod
    def _extreme(key, a, b):
        return b if (b[1] < a[1] if key == "commit" else b[1] > a[1]) else a

    def _consume(self, line, offset, raw):
        block = _parse(raw)
        if not block:
            if (self._last_header and not self._ui_marked and raw.lstrip().startswith(b"at ")
                    and _UI.search(raw[:600].decode("utf8", errors="replace"))):
                self._add("ui", self._last_header[0], 1, self._last_header[1])
                self._ui_marked = True
            return
        at, level, msg, details = block
        if self.timed % 128 == 0:
            self.index.extend((line, offset, at))
        self.timed += 1
        self._time(at)
        self._last_header = (at, line)
        self._ui_marked = "ArchitectIcons ::" in msg or bool(_UI.search(details))
        if self._ui_marked:
            self._add("ui", at, 1, line)
        if msg.startswith(("Initializing new game with mods", "Loading game from file")):
            self.latest_game = at
        level = PLAYER_LEVELS.get(level, level)
        if level in ("ERROR", "WARNING"):
            self._add("errors" if level == "ERROR" else "warnings", at, 1, line)
        try:
            if "[TextureResidency]" in msg and (move := _MOVED.search(msg)):
                amount = float(move[1]) * {"kib": 1/1024, "mib": 1, "gib": 1024}[move[2].lower()]
                if 0 < amount < 1e8:
                    self._add("vram", at, round(amount, 4), line)
            if "[WPP]" not in msg:
                return
            if found := _MEMORY.search(msg):
                values = [("rise", found[1]), ("private", found[2])]
                if commit := _COMMIT.search(msg):
                    values.append(("commit", commit[1]))
                for metric, token in values:
                    if len(token) < 16:
                        self._add(metric, at, int(token.replace(",", "")), line)
            if hang := _HANG.search(msg):
                seconds = float(hang[2])
                if not 0 < seconds < 86400:
                    return
                if self.open_stall and hang[1] != "응답 없음":
                    self.series["stall"].pop()
                self.open_stall = not hang[1].startswith("다시")
                self._add("stall", at, seconds, line, *(["open"] if self.open_stall else []))
        except (ValueError, OverflowError):
            return

    def _sync(self, path):
        peer = recording_path(path)
        with path.open("rb") as log:
            reset = path != self.path or not self.log.valid(log) or bool(self.peer and self.peer != peer)
            if peer and not reset:
                with peer.open("rb") as f:
                    reset = not self.frames.valid(f)
            if reset:
                self._reset(path)
            self.peer = peer
            try:
                for item in self.log.append(log):
                    self._consume(*item)
                if peer:
                    with peer.open("rb") as f:
                        for line, offset, raw in self.frames.append(f, sample=True):
                            if sample := _frame(raw):
                                at, key, ms, tag = sample
                                self._time(at)
                                self._add(key, at, ms, -line, tag)
                if not self.log.valid(log):
                    raise SourceChanged()
            except Exception:
                self._reset(None)
                raise

    def read(self, path, start=0, end=0):
        with self.lock:
            self._sync(Path(path))
            if start == -1:
                start = self.latest_game
            elif start == -2:
                start = self.last - 300000
            lo = max(self.first, int(start or 0))
            hi = min(self.last, int(end or self.last))
            if hi < lo:
                lo, hi = self.first, self.last
            step = max(1, math.ceil((hi - lo + 1) / _LIMIT))
            result, counts = {}, {}
            for key, points in self.series.items():
                # Do not collapse separate attempts just because a long recording
                # maps two clicks into the same chart pixel. Zoom keeps them distinct.
                visible = [p for p in points if lo <= p[0] <= hi]
                if 0 < len(visible) <= _LIMIT:
                    counts[key] = len(visible)
                    result[key] = [list(p) for p in sorted(visible, key=lambda p: p[0])]
                    continue
                if visible:
                    buckets = {}
                    for p in visible:
                        k = (p[0] - lo) // step
                        buckets[k] = self._extreme(key, buckets[k], p) if k in buckets else p
                    counts[key] = len(visible)
                    result[key] = [list(buckets[k]) for k in sorted(buckets)]
            return {"session": self.session, "first": self.first, "last": self.last, "start": lo, "end": hi,
                    "latestGame": self.latest_game, "series": result, "counts": counts, "timed": self.timed,
                    "sampled": bool(self.frames.lines), "limited": self.truncated}

    def _near(self, stream, at, radius, line):
        # Sparse checkpoints avoid re-parsing the whole log on each click. Include
        # the prior span for stacks and messages written concurrently by workers.
        lo, hi = at - radius, at + radius
        begin, stop = 0, self.log.size
        number = 1
        index = self.index
        for i in range(3, len(index), 3):
            if index[i+2] < lo and (line < 0 or index[i] < line):
                number, begin = index[i-3], index[i-2]
            if index[i-1] > hi and (line < 0 or index[i-3] > line):
                stop = index[i+1]
                break
        row = None
        for n, _, raw, _ in _events(stream, begin, stop, number - 1):
            entry = _parse(raw)
            if entry:
                if row:
                    yield row
                row = None
                clock, level, msg, details = entry
                if lo <= clock <= hi or n == line:
                    row = dict(line=n, at=clock, level=PLAYER_LEVELS.get(level, level),
                               message=msg[:1200], details=details)
            elif row and len(row["details"]) < 3072:
                extra = raw[:3072].decode("utf-8", errors="replace").rstrip()
                row["details"] = (row["details"] + "\n" + extra)[:3072]
        if row:
            yield row

    def context(self, path, session, line, seconds=5):
        with self.lock:
            path = Path(path)
            if session != self.session or path != self.path or seconds not in (2, 5, 10, 15, 30, 60):
                raise SourceChanged()
            found = next((p for points in self.series.values() for p in points if p[2] == line), None)
            if not found:
                raise SourceChanged()
            at = found[0]
            if self.peer:
                with self.peer.open("rb") as peer:
                    if not self.frames.valid(peer):
                        raise SourceChanged()
            before, center, after = [], [], []
            total = 0
            with path.open("rb") as f:
                if not self.log.valid(f):
                    raise SourceChanged()
                for row in self._near(f, at, seconds * 1000, line):
                    total += 1
                    if row["line"] == line:
                        center.append(row)
                    elif (row["at"], row["line"]) < (at, line):
                        before.append(row)
                        if len(before) > 40:
                            before.pop(0)
                    elif len(after) < 40:
                        after.append(row)
                if not self.log.valid(f) or (line > 0 and not center):
                    raise SourceChanged()
            rows = before + center + after
            for row in rows:
                row["details"] = row["details"].strip()
                row["kind"] = _kind(row["message"], row["level"], row["details"])
            def nearby(key):
                return (p for p in self.series.get(key, ()) if abs(p[0] - at) <= seconds * 1000)

            clicks = sorted(nearby("click"), key=lambda p: abs(p[0] - at))[:5]
            peak = max(nearby("frame"), key=lambda p: p[1], default=None)
            return {"rows": rows, "at": at, "omitted": total - len(rows),
                    "nearClicks": clicks, "maxFrame": peak}
