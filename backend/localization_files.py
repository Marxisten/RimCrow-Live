"""Read comparable Simplified Chinese text from RimWorld's loaded folders only."""
from __future__ import annotations

import hashlib
import os
import re
import stat
from pathlib import Path
from xml.etree import ElementTree as ET

from backend.i18n.language_registry import normalize_language_code
from backend.text_search.effective_files import (
    _choose_best_version, _entry_is_active, _normalize_version_key, _parse_condition_values,
)

_HAN = re.compile(r"[\u3400-\u9fff]")
_KANA = re.compile(r"[\u3040-\u30ff]")
_PLACEHOLDER = re.compile(r"^(?:todo|tbd|fixme|待翻译|待汉化|未翻译|未汉化|untranslated)(?:\b|[:：])", re.I)
_MAX_FILE = 8 * 1024 * 1024
_MAX_FILES = 6000
_MAX_TOTAL = 96 * 1024 * 1024


def _plain(path):
    info = path.lstat()
    return not (stat.S_ISLNK(info.st_mode) or
                getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _xml(path):
    with path.open("rb") as stream:
        data = stream.read(_MAX_FILE + 1)
    if len(data) > _MAX_FILE or b"<!DOCTYPE" in data.upper():
        raise ValueError("unsupported XML")
    return ET.fromstring(data)


def _children(path):
    # DirEntry uses Windows enumeration metadata; do not open each asset just to stat it.
    with os.scandir(path) as entries:
        return {e.name.casefold(): Path(e.path) for e in entries if not e.name.startswith(".")
                and e.is_dir(follow_symlinks=False) and _not_redirected(e)}


def _not_redirected(entry):
    return os.name != "nt" or not (
        entry.stat(follow_symlinks=False).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _folders(root, version, active, state):
    """Match the search planner's version and condition rules. Never follow a path out of a Mod."""
    plan = root / "LoadFolders.xml"
    children = _children(root)
    if plan.is_file() and _plain(plan):
        try:
            versions = {_normalize_version_key(e.tag): e for e in _xml(plan) if e.findall("li")}
            versions.pop(None, None)
            if versions:
                chosen = _choose_best_version(versions, version)
                dlcs = {"core"} | {p.split(".")[-1] for p in active if p.startswith("ludeon.rimworld.")}
                tokens = active | {p + "_steam" for p in active}
                for entry in versions[chosen].findall("li"):
                    for key, value in entry.attrib.items():
                        if key.lower() in ("ifmodactive", "ifmodactiveall", "ifmodnotactive"):
                            state["conditions"].update(p.removesuffix("_steam") for p in _parse_condition_values(value))
                        else:
                            state["conditions"].add("ludeon.rimworld.*")
                    if not _entry_is_active(entry, tokens, dlcs):
                        continue
                    path = root
                    for part in (entry.text or "").strip().replace("\\", "/").split("/"):
                        if part in ("", "."):
                            continue
                        if part == ".." or ":" in part:
                            state["incomplete"] = True
                            break
                        path = (children if path == root else _children(path)).get(part.casefold())
                        if path is None:
                            break
                    else:
                        yield path
                return
            state["incomplete"] = True
        except (ET.ParseError, ValueError, OSError, LookupError):
            state["incomplete"] = True
    yield root
    if "common" in children:
        yield children["common"]
    versions = {_normalize_version_key(name): path for name, path in children.items()}
    versions.pop(None, None)
    if versions:
        yield versions[_choose_best_version(versions, version)]


def _trees(folder):
    # Only game data. Ignore archived languages, Source/, About/, textures and translated titles.
    children = _children(folder)
    if "defs" in children:
        yield children["defs"], "defs", False
    if "languages" not in children:
        return
    for lang, path in _children(children["languages"]).items():
        name = re.split(r"\s*[(（]", lang, maxsplit=1)[0].strip()
        code = normalize_language_code(name)
        chinese = code == "zh-CN" or name in ("zh-hans", "chs", "简体中文")
        if chinese or code == "en":
            for kind, tree in _children(path).items():
                if kind in ("keyed", "definjected"):
                    yield tree, kind, chinese


def _walk(tree):
    stack = [tree]
    while stack:
        with os.scandir(stack.pop()) as entries:
            for entry in sorted(entries, key=lambda e: e.name):
                if entry.name.startswith(".") or not _not_redirected(entry):
                    continue
                if entry.is_dir(follow_symlinks=False):
                    stack.append(entry.path)
                elif entry.name.lower().endswith(".xml") and entry.is_file(follow_symlinks=False):
                    yield Path(entry.path), entry.stat(follow_symlinks=False)


def _entries(xml, kind, subtype):
    if kind == "defs":
        for item in xml:
            if item.get("Abstract", "").lower() == "true":
                continue
            name = (item.findtext("defName") or "").strip()
            if not name:
                continue
            # Nested and inherited fields may only exist after patching. Do not infer their presence.
            for field in ("label", "description", "jobString", "reportString", "labelShort"):
                value = item.findtext(field)
                if value:
                    yield f"{item.tag}/{name}.{field}", value
    else:
        for item in xml:
            key = item.tag if kind == "keyed" else f"{subtype}/{item.tag}"
            yield key, "".join(item.itertext())


def _chinese(text):
    return bool(_HAN.search(text)) and not _KANA.search(text)


def _content(files, state):
    required, translated = {}, {}
    for file, kind, subtype, zh in files:
        try:
            for name, text in _entries(_xml(file), kind, subtype):
                text = text.strip()
                if not text:
                    continue
                if zh:
                    if not _PLACEHOLDER.match(text):
                        translated[name] = text
                elif any(c.isalpha() for c in re.sub(r"<[^>]*>|\{[^{}]*\}", "", text)):
                    required[name] = text
        except (ET.ParseError, ValueError, OSError, LookupError):
            state["incomplete"] = True
    # Identical English template paragraphs are not evidence of translation.
    native = {key for key, text in required.items() if _chinese(text)}
    native.update(k for k, text in translated.items()
                  if k in required and (text != required[k] or _chinese(text) or len(text) <= 4))
    return {"keys": sorted(required), "zh": sorted(translated), "native": sorted(native)}


def read_terms(row, version, active, previous=None):
    """Cache by the actual selected file set, including in-place edits below a stable root."""
    state = {"incomplete": False, "conditions": set()}
    digest = hashlib.sha256(b"localization-v2")
    files = []
    size = 0
    root = Path(row["path"])
    try:
        for folder in dict.fromkeys(_folders(root, version, active, state)):
            for tree, kind, zh in _trees(folder):
                for path, info in _walk(tree):
                    size += info.st_size
                    if len(files) >= _MAX_FILES or size > _MAX_TOTAL:
                        raise ValueError("over budget")
                    digest.update(str((str(path.relative_to(root)), info.st_mtime_ns, info.st_size)).encode('utf-8'))
                    subtype = path.relative_to(tree).parts[0] if kind == "definjected" else ""
                    files.append((path, kind, subtype, zh))
    except (OSError, ValueError, RecursionError):
        state["incomplete"] = True
    stamp = digest.hexdigest()
    state["conditions"] = sorted(state["conditions"])
    if (previous and not state["incomplete"] and not previous.get("incomplete")
            and previous.get("stamp") == stamp and previous.get("conditions") == state["conditions"]):
        return previous
    data = _content(files, state)
    return dict(data, **state, stamp=stamp)
