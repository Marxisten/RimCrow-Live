"""Manage independent opt-in assemblies in our existing Companion."""
from hashlib import sha256
import os
from pathlib import Path
import re
import tempfile
import threading
import xml.etree.ElementTree as ET


_LOCK = threading.Lock()


def _safe(base, name):
    p = base / name
    if p.is_symlink() or p.resolve() != base.resolve() / name:
        raise ValueError("link")
    return p


def _atomic(path, content):
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
            f.write(content)
        os.replace(tmp, path)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def _our_pack(folder):
    xml = _safe(_safe(folder, "About"), "About.xml")
    if xml.is_file() and xml.stat().st_size <= 131072:
        try:
            return (ET.parse(xml).findtext("packageId") or "").strip().lower() == "rimcrow.companion"
        except (ET.ParseError, ValueError):
            pass
    return False


def configure_sampling(tool_root, resources, game_version, tools_enabled, enabled=None):
    return _configure("RimCrowTiming", tool_root, resources, game_version, tools_enabled, enabled)


def configure_profiler(tool_root, resources, game_version, tools_enabled, enabled=None):
    return _configure("RimCrowProfiler", tool_root, resources, game_version, tools_enabled, enabled)


def _configure(component, tool_root, resources, game_version, tools_enabled, enabled):
    """This setting follows the shared tool pack. No load list or game config writes."""
    if enabled is not None and not isinstance(enabled, bool):
        raise ValueError("invalid flag")
    with _LOCK:
        folder = _safe(Path(tool_root), "RimCrowCompanion")
        version = _safe(folder, "1.7")
        dest = _safe(_safe(version, "Assemblies"), f"{component}.dll")
        flag = _safe(version, f"{component}.enabled")
        signature = _safe(version, f"{component}.sha256")
        payload = Path(resources) / f"build/sampling/{component}.dll"
        reason = ""
        if not re.match(r"^1\.7\b", str(game_version or "")):
            reason = "version"
        elif not _our_pack(folder) or (folder / "LoadFolders.xml").exists():
            reason = "companion"
        elif not tools_enabled:
            reason = "tools"
        elif not payload.is_file() or not 1024 <= payload.stat().st_size <= 262144:
            reason = "payload"
        on = flag.is_file() and flag.stat().st_size < 10 and flag.read_bytes().strip() == b"on"
        if enabled is True:
            if reason:
                raise ValueError(reason)
            data = payload.read_bytes()
            if not data.startswith(b"MZ"):
                raise ValueError("payload")
            digest = sha256(data).hexdigest().encode("ascii")
            old = None
            if dest.exists():
                if dest.stat().st_size > 262144:
                    raise ValueError("unexpected file")
                old = sha256(dest.read_bytes()).hexdigest().encode("ascii")
                if old != digest and not (signature.is_file() and signature.stat().st_size == 64
                                          and signature.read_bytes() == old):
                    raise ValueError("unmanaged")
            if flag.exists() and (flag.stat().st_size >= 10 or flag.read_bytes().strip() not in (b"on", b"off")):
                raise ValueError("unmanaged")
            if signature.exists() and (signature.stat().st_size != 64 or not re.fullmatch(b"[0-9a-f]{64}", signature.read_bytes())):
                raise ValueError("unmanaged")
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists() or old != digest:
                _atomic(dest, data)
            _atomic(signature, digest)
            _atomic(flag, b"on\n")
            on = True
        elif enabled is False and on:
            _atomic(flag, b"off\n")
            on = False
        return {"enabled": bool(on and dest.is_file()), "available": not reason, "reason": reason}
