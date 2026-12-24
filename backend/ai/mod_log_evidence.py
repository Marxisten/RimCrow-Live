"""Read-only Player / Companion log evidence. A match is an association, not a cause."""

from __future__ import annotations

import io
import json
import os
import re
from dataclasses import dataclass, field
from functools import cached_property
from itertools import islice
from pathlib import Path

from backend.utils.player_log import PLAYER_HEADER
from backend.utils.tools import normalize_companion_package_id as _pid

_MAX_BYTES = 16 * 1024 * 1024
_MAX_LINES = 150_000
_MAX_ROWS = 500
_MAX_LINE = 64 * 1024

_VERSION = re.compile(r"\bRimWorld(?:\s+version)?[: ]+v?(\d\.\d{1,2}(?:\.\d{1,8}){0,2})\b", re.I)
_REF = re.compile(r"\[Ref [0-9a-f]+\]", re.I)
_FRAME = re.compile(r"^(?:at\s+)?(?=[\w.$+<>]+[.:])([\w.$+<>]+)(?::\w+)?\s*\(")
_LOCATION = re.compile(r"^\(?(?:source )?file(?:name)?\s*:", re.I)
_FRAMEWORK = {"harmonylib", "harmony", "0harmony", "monomod", "mono", "system", "mscorlib",
              "unityengine", "rimworld", "verse", "waylith", "rimworldwaylith", "microsoft", "rimcrowcompanion"}
_PACKAGE = re.compile(r"(?<![\w.-])[\w-]+(?:\.[\w-]+)+", re.ASCII)
_ASSEMBLY = re.compile(r"""\bassembly\s+['"]([\w.-]+)(?:,|["'])""")
_QUOTED = re.compile(r"""\[([^\]\n]{1,180})\]|"([^"\n]{1,180})"|'([^'\n]{1,180})'""")
_MOD_CONFLICT = re.compile(
    r"\bmod\s+(\S.{0,179}?)\s+(?:is\s+)?(?:incompatible|conflicts?)\s+with\s+"
    r"(?:mod\s+)?([^;,\n]{1,180})(?=$|[;,])"
)
_WORKSHOP = re.compile(r"(?:/294100/|workshop(?:[ _-]?id)?[\s:#=]+|filedetails/\?id=)(\d{5,14})\b")
_PATH = re.compile(r"(?<![\w/])(?:[a-z]:/|/)")
_REDACT = re.compile(
    r"""https?://\S+|(?:[a-z]:)?[\\/]users[\\/][^\\/]+|/home/[^/]+|"""
    r"""(?<![\w.+-])[\w.+-]{1,64}@[\w.-]+|"""
    r"""\b(?:authorization|cookie)['"]?\s*[:=][^\n]+|"""
    r"""\b(?:bearer\s+|(?:(?:\w+[_-])?token|secret|password|api[_-]?key|steamid)"""
    r"""['"]?\s*[:=]\s*(?:bearer\s+)?)(?:"[^"]*"|'[^']*'|\S+)""", re.I,
)


def _excerpt(text, limit=320):
    clean = _REDACT.sub("***", text)
    clean = re.sub(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff\u202a-\u202e]", " ", clean)
    clean = " ".join(clean.split())
    return clean if len(clean) <= limit else clean[:limit-1] + "…"


def _note_version(result, text):
    # Some Companion banners announce only major.minor before the full build.
    if result["version"].count(".") < 2 and (found := _VERSION.search(text)):
        result["version"] = found[1]


def _kind(message, level="", inferred=""):
    if level in {"INFO", "DEBUG", "TRACE"}:
        return ""
    text = message.lower()
    if "key binding conflict" in text or "keybinding conflict" in text:
        return "keybinding"
    if any(s in text for s in ("incompatible with", "conflict with", "conflicts with", "conflict:",
                               "same packageid", "duplicate package", "duplicate def", "assembly conflict")):
        return "conflict"
    if inferred in {"CrossRefError", "MissingReference"} or any(s in text for s in (
        "could not resolve cross-reference", "could not resolve reference", "could not load reference",
        "duplicate stacktrace",
    )):
        return "reference"
    if inferred == "PatchWarning" or ("patch" in text and any(s in text for s in (
        "failed", "error", "exception", "could not", "obsolete method",
    ))):
        return "patch"
    if inferred in {"MissingDef", "MissingTexture"} or any(s in text for s in (
        "missing dependency", "missing dependencies", "missing mod", "missing assembly",
        "could not load file or assembly", "not defined in any loaded mods", "failed to find any texture",
        "could not load unityengine.texture2d", "could not find mod", "requires mod",
    )):
        return "missing"
    if level == "EXCEPTION" or "exception" in text or inferred in {
        "NullReference", "TickException", "DrawException", "OutOfMemory",
    }:
        return "exception"
    if level in {"ERROR", "FATAL", "CRITICAL", "ASSERT"} or inferred or re.search(
        r"\b(?:error|failed|failure|fatal|crash)\b|could not load|could not allocate|has errors", text
    ):
        return "other"
    return ""


def _register(mapping, key, pid):
    """A shared alias cannot establish ownership, even if one mod appears first."""
    if key and mapping.setdefault(key, pid) != pid:
        mapping[key] = None


def _dll_names(path):
    # Only inspect directory entries in usual RimWorld assembly locations. Never load DLLs.
    def entries(root):
        try:
            with os.scandir(root) as it:
                yield from islice(it, 256)
        except (OSError, ValueError):
            return

    directories = []
    for entry in entries(path):
        name = entry.name.lower()
        if name.endswith(".dll"):
            yield name[:-4]
        elif not entry.is_symlink():
            if name == "assemblies":
                directories.append(entry.path)
            elif re.fullmatch(r"common|v?\d\.\d{1,2}", name):
                directories.append(os.path.join(entry.path, "Assemblies"))
    for directory in directories[:16]:
        for entry in entries(directory):
            if entry.name.lower().endswith(".dll"):
                yield entry.name[:-4].lower()


class _Owners:
    def __init__(self, mods):
        self.ids = set()
        self.workshop, self.names, self.paths = {}, {}, {}
        self.roots = []
        for mod in mods:
            pid = _pid(mod.get("package_id"))
            if not pid:
                continue
            self.ids.add(pid)
            _register(self.workshop, str(mod.get("workshop_id") or "").strip(), pid)
            _register(self.names, str(mod.get("name") or "").strip().lower(), pid)
            path = str(mod.get("path") or "").strip()
            if path:
                _register(self.paths, path.replace("\\", "/").rstrip("/").lower(), pid)
                stats = mod.get("file_stats")
                if isinstance(stats, dict) and stats.get("code_dll") == 0:
                    continue
                if os.path.isabs(path) and not path.startswith(("\\\\", "//")):
                    self.roots.append((path, pid))

    @cached_property
    def assemblies(self):
        owners = {}
        for root, pid in self.roots:
            for name in _dll_names(root):
                if name.split(".")[0] not in _FRAMEWORK:
                    _register(owners, name, pid)
        return owners

    def _named(self, alias):
        alias = alias.strip()
        pid = _pid(alias)
        if pid in self.ids:
            return pid
        if alias not in self.names:
            # Companion and mod logging prefixes often include a trailing build.
            alias = re.sub(r" v\d+(?:\.\d+){1,3}$", "", alias)
        return self.names.get(alias)

    def explicit(self, message):
        if not self.ids:
            return
        text = message.replace("\\", "/").lower()
        # Dependencies embedded in XML error context identify referenced packages,
        # not the mod that supplied the invalid dependency definition.
        if "moddependency" in text:
            text = text.partition("<packageid>")[0]
        for workshop in _WORKSHOP.findall(text):
            yield self.workshop.get(workshop)
        text = re.sub(r"https?://\S+", "", text)
        for token in _PACKAGE.findall(text):
            pid = _pid(token)
            if pid in self.ids:
                yield pid
            elif token.endswith(".dll"):
                yield self.assemblies.get(token[:-4])
        for assembly in _ASSEMBLY.findall(text):
            yield self.assemblies.get(assembly.removesuffix(".dll"))
        for match in _QUOTED.finditer(text):
            yield self._named(next(v for v in match.groups() if v))
        for source, other in _MOD_CONFLICT.findall(text):
            yield self._named(source)
            yield self._named(other.rstrip("."))
        if not self.paths:
            return
        for start in islice(_PATH.finditer(text), 8):
            candidate = text[start.start():start.start()+1024]
            for end in islice(re.finditer(r"/|$", candidate), 24):
                yield self.paths.get(candidate[:end.start()])

    def frame_owner(self, symbol):
        parts = symbol.lower().split(".")
        if parts[0] in _FRAMEWORK:
            return None
        for size in range(min(8, len(parts) - 1), 0, -1):
            name = ".".join(parts[:size])
            if name in self.assemblies:
                return self.assemblies[name]
        return None


@dataclass(slots=True)
class _Event:
    line: int = field(compare=False)
    message: str
    kind: str
    details: list[str] = field(default_factory=list)
    related_ids: list[str] = field(default_factory=list)
    related_files: list[str] = field(default_factory=list)
    count: int = field(default=1, compare=False)


def _strings(items):
    return [s for s in items[:32] if isinstance(s, str)] if isinstance(items, list) else []


def _row(event, owners):
    details = [line.strip() for line in event.details[:64]]
    duplicate = next((s for s in [event.message, *details] if "duplicate stacktrace" in s.lower()), "")
    ids = list(owners.explicit(event.message))
    if not duplicate:
        ids.extend(pid for pid in map(_pid, event.related_ids) if pid != "brrainz.harmony")
        for file in event.related_files + [s for s in details if _LOCATION.match(s)]:
            ids.extend(owners.explicit(file))
    pids = list(dict.fromkeys(pid for pid in ids if pid in owners.ids))
    match = "explicit" if pids else "unresolved"
    detail = duplicate if duplicate != event.message else ""
    if not duplicate and event.kind in {"patch", "exception"}:
        for line in details:
            frame = _FRAME.match(line)
            if not frame or frame[1].lower().split(".")[0] in _FRAMEWORK:
                continue
            detail = line
            if not pids and (owner := owners.frame_owner(frame[1])):
                pids, match = [owner], "stack"
            break
    return {
        "line": event.line, "message": _excerpt(event.message), "kind": event.kind,
        "pids": pids, "count": event.count, "match": match, "detail": _excerpt(detail, 240),
    }


def _companion(line, number, result):
    try:
        raw = json.loads(line)
    except (ValueError, RecursionError):
        return
    if not isinstance(raw, dict) or not isinstance(raw.get("message"), str):
        return
    context = raw.get("context") if isinstance(raw.get("context"), dict) else {}
    message = raw["message"].strip()
    version = raw.get("gameVersion") or context.get("gameVersion")
    _note_version(result, "RimWorld " + version if isinstance(version, str) else message)
    level = raw["level"].upper() if isinstance(raw.get("level"), str) else ""
    if not message or level in {"INFO", "DEBUG", "TRACE"}:
        return
    message, _, lines = message.partition("\n")
    inferred = context.get("inferredType")
    kind = _kind(message, level, inferred if isinstance(inferred, str) else "")
    if kind:
        details = raw.get("details") or raw.get("stackTrace")
        if isinstance(details, str):
            lines += "\n" + details
        count = raw.get("count")
        return _Event(
            number, message, kind, lines.splitlines(),
            _strings(context.get("relatedModIds")), _strings(context.get("relatedFiles")),
            count if type(count) is int and 0 < count < 1_000_000 else 1,
        )


def _events(stream, companion, result):
    pending = None
    for number, line in enumerate(stream, 1):
        if number > _MAX_LINES:
            result["truncated"] = True
            break
        result["scanned"] = number
        if len(line) > _MAX_LINE:
            result["truncated"] = True
            line = ""
        line = line.strip()
        if companion:
            if event := _companion(line, number, result):
                yield event
            continue
        header = PLAYER_HEADER.match(line)
        if header:
            line = line[header.end():]
        _note_version(result, line)
        nested = line.startswith(("--->", "--- End of inner exception", "at ", "- ", "(wrapper "))
        ref = _REF.match(line) and pending and pending.kind != "reference"
        if ref and pending.details and "duplicate stacktrace" in line.lower():
            if line == pending.details[-1]:
                pending.count += 1
                continue
            ref = False
        if not header and (ref or nested or _LOCATION.match(line) or _FRAME.match(line)):
            if pending and len(pending.details) < 64:
                pending.details.append(line)
                if line.startswith("--->") and _kind(line) == "patch":
                    pending.kind = "patch"
            continue
        if pending:
            yield pending
            pending = None
        if kind := _kind(line, header["level"] if header else ""):
            pending = _Event(number, line, kind)
    if pending:
        yield pending


def _collapse_repeats(events):
    """Avoid re-matching and re-sanitizing every frame of a repeating UI error."""
    previous = None
    for event in events:
        if previous == event:
            previous.count += event.count
        else:
            if previous:
                yield previous
            previous = event
    if previous:
        yield previous


def analyze_game_log(filepath, mods):
    """Analyze an already-resolved game log. scanned and line refer to physical file lines."""
    result = {"rows": [], "scanned": 0, "truncated": False, "version": ""}
    with open(filepath, "rb") as stream:
        data = stream.read(_MAX_BYTES + 1)
    if len(data) > _MAX_BYTES:
        result["truncated"] = True
        data = data[:_MAX_BYTES].rpartition(b"\n")[0]
    encoding = "utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    companion = "realtime" in Path(filepath).name.lower()
    owners = _Owners(mods)
    groups = {}
    with io.TextIOWrapper(io.BytesIO(data), encoding=encoding, errors="replace") as stream:
        for event in _collapse_repeats(_events(stream, companion, result)):
            row = _row(event, owners)
            text = row["message"] + "\n" + row["detail"]
            signature = re.sub(r"0x[0-9a-f]+|(?<=pawn_)\d+|(?<=thing_)\d+", "#", text.lower())
            key = (row["kind"], signature, tuple(row["pids"]), row["match"])
            if key in groups:
                groups[key]["count"] += row["count"]
            elif len(groups) < _MAX_ROWS:
                groups[key] = row
            else:
                result["truncated"] = True
    result["rows"] = list(groups.values())
    return result
