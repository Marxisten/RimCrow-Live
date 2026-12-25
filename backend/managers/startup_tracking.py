"""Opt-in control of Loading Progress. Never write to the game's active Scribe file."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import time

from lxml import etree as xml

_LOCK = threading.RLock()
_CLASS = "ilyvion.LoadingProgress.Settings"
_FLAGS = ("trackStartupLoadingImpact", "autoSaveStartupImpactReport")
_TICKS = 621355968000000000
_NAME = "Mod_{}_LoadingProgressMod.xml"
_MAX = 1024 * 1024


def epoch_ms(ticks):
    return (int(ticks) - _TICKS) // 10000


def safe(root, path):
    """Require real children, including on Windows where a junction isn't a symlink."""
    if not root.is_absolute() or path.is_symlink() or path.resolve() != root.resolve() / path.relative_to(root):
        raise ValueError("unexpected location")
    return path


def limited(path, limit):
    with path.open("rb") as fh:
        data = fh.read(limit + 1)
    if len(data) > limit:
        raise ValueError("file too large")
    return data


def parse_xml(raw):
    try:
        node = xml.fromstring(raw, xml.XMLParser(resolve_entities=False, no_network=True, load_dtd=False))
    except xml.XMLSyntaxError as exc:
        raise ValueError("bad xml") from exc
    if node.getroottree().docinfo.doctype:
        raise ValueError("unexpected doctype")
    return node


def _atomic(path, data):
    path.parent.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as fh:
        temp = Path(fh.name)
        try:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        except BaseException:
            fh.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def _resolve(root, folder):
    config = safe(root, root / "Config")
    if folder and (len(folder) > 160 or re.search(r'[\\/:*?"<>|\x00-\x1f]', folder) or folder in {".", ".."}):
        raise ValueError("invalid folder")
    if not config.is_dir():
        return None
    if folder:
        return safe(root, config / _NAME.format(folder))
    candidates = list(config.glob(_NAME.format("*")))
    return safe(root, candidates[0]) if len(candidates) == 1 else None


def _parse(raw):
    document = parse_xml(raw)
    node = document.find("ModSettings")
    if (document.tag != "SettingsBlock" or len(document.findall("ModSettings")) != 1
            or node.get("Class") != _CLASS):
        raise ValueError("unexpected settings")
    values = []
    for flag in _FLAGS:
        hits = node.findall(flag)
        value = node.findtext(flag)
        if len(hits) > 1 or (value is not None and value.strip().lower() not in {"true", "false"}):
            raise ValueError("invalid flag")
        values.append(value)
    return document, node, values


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _update(state, values, enabled, node, doc, raw, path, store):
    # Keep a byte-exact fallback and only restore our two values after a game-side resave.
    backup = safe(store, store / (path.name + ".bak"))
    if enabled or not state.get("original"):
        _atomic(backup, raw)
        state.update(original=values if enabled else [None, None], before=_hash(raw))
    restore = state["original"]
    if (not isinstance(restore, list) or len(restore) != 2
            or any(v is not None and (not isinstance(v, str) or v.strip().lower() not in {"true", "false"}) for v in restore)):
        raise ValueError("invalid restoration state")
    for flag, value in zip(_FLAGS, ["True", "True"] if enabled else restore):
        child = node.find(flag)
        if value is None:
            if child is not None:
                node.remove(child)
        else:
            if child is None:
                child = xml.SubElement(node, flag)
            child.text = value
    new = xml.tostring(doc, encoding="utf-8", xml_declaration=True)
    if not enabled and state.get("written") == _hash(raw) and backup.is_file():
        original = limited(backup, _MAX)
        if state.get("before") == _hash(original) and _parse(original)[2] == restore:
            new = original
    if path.exists() and limited(path, _MAX) != raw:
        raise ValueError("settings changed")
    state["written"] = _hash(new)
    return new


def _state_file(root):
    return safe(root, root / "RimCrowStartup" / "tracking.json")


def _load(path):
    if not path.exists():
        return {}
    state = json.loads(limited(path, 8192))
    if not isinstance(state, dict) or not isinstance(state.get("folder", ""), str):
        raise ValueError("bad state")
    return state


def configure(root, enabled=None, *, running=False, folder=""):
    """When playing only queue intent. A subsequent RimCrow launch applies it once."""
    if enabled is not None and type(enabled) is not bool:
        raise ValueError("switch must be boolean")
    root = Path(root)
    with _LOCK:
        state_file = _state_file(root)
        state = _load(state_file)
        path = _resolve(root, folder)
        if path is None:
            if enabled is not None:
                raise ValueError("no unique config")
            return dict(enabled=False, pending=False, available=False)
        folder = path.name[4:-len("_LoadingProgressMod.xml")]
        if state.get("folder") != folder:
            state = dict(folder=folder)
        raw = (limited(path, _MAX) if path.exists() else
               f'<SettingsBlock><ModSettings Class="{_CLASS}"/></SettingsBlock>'.encode())
        doc, node, values = _parse(raw)
        active = all((v or "").strip().lower() == "true" for v in values)
        if enabled is not None:
            state.pop("pending", None)
            if enabled != active:
                if running:
                    state["pending"] = enabled
                else:
                    data = _update(state, values, enabled, node, doc, raw, path, state_file.parent)
                    if enabled:
                        _atomic(state_file, json.dumps(state).encode())
                    _atomic(path, data)
                    if not enabled:
                        state = dict(folder=folder)
                    active = enabled
            _atomic(state_file, json.dumps(state).encode())
        return dict(enabled=state.get("pending", active), pending="pending" in state, available=True,
                    harmony=(node.findtext("timeHarmonyHooks") or "").lower() == "true")


def apply_pending(root):
    root = Path(root)
    with _LOCK:
        state = _load(_state_file(root))
        if type(state.get("pending")) is not bool:
            return False
        configure(root, state["pending"], folder=state["folder"])
        return True


def live_stage(root, running, process_started=None):
    """The marker is rewritten per stage, not per second. It can outlive a crash."""
    root = Path(root)
    try:
        path = safe(root, root / "StartupImpactInProgress.txt")
        stamp = path.stat().st_mtime
        lines = limited(path, 4096).decode("utf-8-sig").splitlines()
        data = dict(line.split("=", 1) for line in lines if "=" in line)
        started = epoch_ms(data["startedAtUtcTicks"])
        stage = data.get("stage") or "Initializing"
        now = int(time.time() * 1000)
        if (data.get("version") != "1" or not re.fullmatch(r"[A-Za-z0-9_]{1,96}", stage)
                or started <= 0 or started > now + 5000):
            return None
        current = running and (not process_started or started + 3000 >= process_started * 1000)
        return dict(state="loading" if current else "interrupted", stage=stage, started=started,
                    elapsed_ms=max(0, now - started) if current else None,
                    stage_ms=max(0, now - int(stamp * 1000)) if current else None,
                    count=max(0, min(int(data.get("modsLoaded") or 0), 100000)))
    except (ValueError, KeyError, OSError, RuntimeError, OverflowError):
        return None
