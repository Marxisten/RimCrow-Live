"""Read-only migration evidence for RimCrow versions predating independent lists."""
import hashlib
import re
from datetime import datetime
from pathlib import Path

from lxml import etree

_STAMP = rb"(\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d(?:\.\d{1,6})?)"
_START = re.compile(rb"^(?:Started:\s+)?" + _STAMP + rb"\s", re.M)
_RESET = re.compile(rb"^" + _STAMP + rb"[ \t]+(?:WARN(?:ING)?|ERROR)[ \t]+\[Verse\][^\r\n]*"
                    rb"Resetting mods config and trying again\.?[ \t]*\r?$", re.M)


def _xml(file):
    with file.open("rb") as stream:
        data = stream.read(2 * 1024 * 1024 + 1)
    if len(data) > 2 * 1024 * 1024:
        raise ValueError("oversize list")
    return etree.fromstring(data, parser=etree.XMLParser(resolve_entities=False, no_network=True))


def _ids(root, path):
    group = root.find(path)
    if group is None:
        raise ValueError("missing list")
    values = [(entry.text or "").strip() for entry in group.findall("li")]
    if len(values) > 4096 or any(not value or len(value) > 256 for value in values):
        raise ValueError("invalid list")
    return values


def _official(pid):
    return pid.lower() == "ludeon.rimworld" or pid.lower().startswith("ludeon.rimworld.")


def _match(manager, disk):
    ctx = manager.context
    config = Path(ctx.mods_config_file).resolve()
    backup = Path(ctx.backup_dir).resolve()
    if Path(getattr(manager, "backup_root", backup)).resolve() != backup:
        return None
    latest = backup / "Latest_ModList.rml"
    if latest.is_symlink() or disk.get("errors") or not isinstance(disk.get("active_mods"), list):
        return None
    if disk.get("source_path") and Path(disk["source_path"]).resolve() != config:
        return None
    config_time = config.stat().st_mtime
    if disk.get("modify_time", int(config_time * 1000)) != int(config_time * 1000):
        return None
    if not all(_official(item) for item in disk["active_mods"]):
        return None

    current = _xml(config)
    version = str(ctx.game_version or "").strip()
    if not version or current.tag != "ModsConfigData" or current.findtext("version", "").strip() != version:
        return None
    if [s.lower() for s in _ids(current, "activeMods")] != [s.lower() for s in disk["active_mods"]]:
        return None
    snapshot_time = latest.stat().st_mtime
    if not 0 < config_time - snapshot_time <= 3600:
        return None
    source = _xml(latest)
    if source.tag != "savedModList" or source.findtext("meta/gameVersion", "").strip() != version:
        return None
    tokens = _ids(source, "modList/ids")
    if source.find("meta/modIds") is not None and _ids(source, "meta/modIds") != tokens:
        return None
    if not any(not _official(token) for token in tokens):
        return None

    # Use only this profile's current session. A previous log can describe a different launch.
    root = Path(ctx.user_data_path).resolve()
    if config.parent.parent != root:
        return None
    log = root / "Logs" / "Player.log"
    if not log.exists():
        log = root / "Player.log"
    with log.open("rb") as f:
        data = f.read(16 * 1024 * 1024)
    first = _START.search(data, 0, 65536)
    if not first:
        return None
    start = datetime.fromisoformat(first[1].decode()).timestamp()
    if not 0 <= start - snapshot_time <= 600 or start > config_time + 1:
        return None
    for event in _RESET.finditer(data):
        reset = datetime.fromisoformat(event[1].decode()).timestamp()
        if reset < start or not -1 <= config_time - reset <= 4:
            continue
        if config.stat().st_mtime != config_time or latest.stat().st_mtime != snapshot_time:
            return None
        identity = [ctx.profile_id, str(config), version, str(snapshot_time), str(config_time), *tokens]
        key = hashlib.sha256("\n".join(identity).encode()).hexdigest()
        return {"active_mods": tokens, "confirmed": True, "key": key}
    return None


def find_launch_recovery(manager, disk_result):
    """Return a migration candidate only. The caller controls whether migration is needed."""
    try:
        return _match(manager, disk_result)
    except (OSError, ValueError, TypeError, AttributeError, RuntimeError, etree.XMLSyntaxError):
        return None
