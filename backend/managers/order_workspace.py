"""Read-only platform/game comparison and a separate, versioned working copy."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time

from backend.load_order import parse_load_order_file
from backend.managers.mgr_load_order import _BACKUP_LOCK


def _read(path):
    try:
        if path and Path(path).is_file():
            parsed = parse_load_order_file(str(path))
            if not parsed.errors:
                return list(parsed.package_tokens or parsed.package_ids)
    except Exception:
        # A concurrently rewritten game XML is unavailable, never an empty list to import.
        return None
    return None


def _tokens(value):
    if not isinstance(value, list) or len(value) > 30000:
        raise ValueError('Invalid load order')
    if any(not isinstance(token, str) or not token.strip() or len(token)>512 or
           any(c in token for c in '\r\n\0') for token in value):
        raise ValueError('Invalid package token')
    return value


def _file(manager, profile_id):
    if not profile_id or manager.context.profile_id != profile_id:
        raise ValueError('Profile changed')
    path = manager.platform_path.with_name('RimCrow_Working.json')
    if path.is_symlink():
        raise ValueError('Invalid working copy')
    return path


def _load(path, profile_id):
    if not path.exists():
        return None, ''
    raw = path.read_bytes()
    record = json.loads(raw)
    if record['profile'] != profile_id:
        raise ValueError('Wrong profile')
    _tokens(record['ids'])
    _tokens(record['base'])
    return record, hashlib.sha256(raw).hexdigest()


def inspect_orders(manager, profile_id):
    with _BACKUP_LOCK:
        path = _file(manager, profile_id)
        try:
            draft, revision = _load(path, profile_id)
        except (OSError, ValueError, TypeError, KeyError):
            # Keep unreadable data untouched. Still report the two real lists.
            draft, revision = None, None
        return dict(profile=profile_id, platform=_read(manager.platform_path),
                    game=_read(manager.context.mods_config_file), draft=draft, revision=revision)


def write_draft(manager, profile_id, payload, expected):
    with _BACKUP_LOCK:
        path = _file(manager, profile_id)
        previous, revision = _load(path, profile_id)
        if expected != revision:
            raise ValueError('Working copy changed')
        if payload is None:
            if previous is not None:
                path.unlink()
            return {'revision':'', 'draft':None}
        record = dict(profile=profile_id, ids=_tokens(payload['ids']), base=_tokens(payload['base']),
                      updated=time.time_ns() // 1_000_000)
        raw = json.dumps(record, ensure_ascii=False, separators=(',',':')).encode('utf8')
        path.parent.mkdir(parents=True,exist_ok=True)
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as out:
                temp = Path(out.name)
                out.write(raw)
                out.flush()
                os.fsync(out.fileno())
            os.replace(temp, path)
        finally:
            if temp:
                temp.unlink(missing_ok=True)
        return {'draft':record, 'revision':hashlib.sha256(raw).hexdigest()}
