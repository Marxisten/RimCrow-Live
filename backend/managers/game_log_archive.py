"""Durable per-profile snapshots of Unity and Companion logs, outside the game directory."""
from datetime import datetime
import hashlib
import os
from pathlib import Path
import re
import tempfile
import threading

from backend.managers.mgr_game import GameManager
from backend.utils.logger import logger
from backend.managers.performance_timeline import recording_path


_DIRECTORY = re.compile(r"\d{8}-\d{6}-[a-f0-9]{16}")
_FAMILIES = ("Player.log", "RimCrow_Realtime.log")
_HISTORY_LIMIT = 10
_LOCK = threading.Lock()


def _folder(context):
    root = getattr(context, "backup_dir", "")
    if not isinstance(root, (str, Path)) or not root or not Path(root).is_absolute():
        return None
    folder = Path(root) / "game-log-history"
    if folder.is_symlink() or folder.resolve() != Path(root).resolve() / folder.name:
        return None
    return folder


def history_files(context):
    """Expose opaque names. Never resolve user text as a relative path."""
    rows = []
    try:
        root = _folder(context)
        if not root or not root.is_dir():
            return []
        for folder in root.iterdir():
            if not _DIRECTORY.fullmatch(folder.name) or folder.is_symlink() or not folder.is_dir():
                continue
            if folder.resolve() != root.resolve() / folder.name:
                continue
            for name in _FAMILIES:
                path = folder / name
                if path.is_symlink() or not path.is_file():
                    continue
                stat = path.stat()
                rows.append({
                    "archived": True, "original": name, "name": f"History_{folder.name}_{name}",
                    "size": stat.st_size, "path": str(path),
                    "mtime": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                })
    except (OSError, RuntimeError) as exc:
        logger.warning("游戏日志归档列表读取失败: %s", exc)
    return sorted(rows, key=lambda item: item["mtime"], reverse=True)


def _sources(context, previous_only):
    version = str(getattr(context, "game_version", "") or "")
    user = getattr(context, "user_data_path", None)
    for suffix in (("-prev.log",) if previous_only else (".log", "-prev.log")):
        # Unity writes to the OS default Player directory, even in a custom RimWorld profile.
        paths = GameManager.get_default_player_log_paths("Player" + suffix, game_version=version)
        for name in paths:
            path = Path(name)
            if path.is_file():
                yield _FAMILIES[0], path
                break
        if user:
            for prefix in ("RimCrow_Realtime", "RMM_Realtime"):
                path = Path(user) / (prefix + suffix)
                if path.is_file():
                    yield _FAMILIES[1], path
                    break


def _snapshot_timing(source, folder):
    """Keep frame measurements paired with the exact launch, never by mtime."""
    peer = recording_path(source)
    if not peer or peer.stat().st_size > 33 * 1024 * 1024:
        return
    dest = folder / "timing.jsonl"
    if dest.is_symlink() or (dest.is_file() and dest.stat().st_size >= peer.stat().st_size):
        return
    tmp = None
    try:
        with peer.open("rb") as f, tempfile.NamedTemporaryFile(dir=folder, delete=False) as out:
            tmp = Path(out.name)
            for part in iter(lambda: f.read(1024 * 1024), b""):
                out.write(part)
                if out.tell() > 33 * 1024 * 1024:
                    return
        os.replace(tmp, dest)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def _capture(root, source, name, existing):
    if source.is_symlink():
        return
    before = source.stat()
    if not before.st_size:
        return
    # A rotated -prev may have the same data with a different timestamp. Check by
    # content so a normal exit followed by a launch never duplicates the file.
    with source.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()[:16]
        for row in existing:
            cached = Path(row["path"])
            if (row["original"] == name and row["size"] == before.st_size
                    and cached.parent.name.endswith("-" + digest)):
                _snapshot_timing(source, cached.parent)
                return
        folder = root / (datetime.fromtimestamp(before.st_mtime).strftime("%Y%m%d-%H%M%S-") + digest)
        if folder.is_symlink() or folder.resolve() != root.resolve() / folder.name:
            raise OSError("不安全的归档目录")
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / name
        stream.seek(0)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=folder, delete=False) as output:
                temporary = Path(output.name)
                copied = hashlib.sha256()
                while chunk := stream.read(1024 * 1024):
                    output.write(chunk)
                    copied.update(chunk)
                if copied.hexdigest()[:16] != digest or output.tell() != before.st_size:
                    raise OSError("日志仍在写入，稍后重试")
            os.utime(temporary, ns=(before.st_atime_ns, before.st_mtime_ns))
            os.replace(temporary, dest)
            _snapshot_timing(source, folder)
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)


def _prune(context):
    for family in _FAMILIES:
        rows = [row for row in history_files(context) if row["original"] == family]
        rows.sort(key=lambda row: Path(row["path"]).stat().st_mtime_ns, reverse=True)
        for row in rows[_HISTORY_LIMIT:]:
            path = Path(row["path"])
            peer = recording_path(path)
            path.unlink(missing_ok=True)
            if peer:
                peer.unlink(missing_ok=True)
            try:
                path.parent.rmdir()  # only empty snapshot directories
            except OSError:
                pass


def capture_logs(context, *, previous_only=False):
    """Complete before managed launch. Failed copies leave the original and previous archive intact."""
    try:
        with _LOCK:
            root = _folder(context)
            if root is None:
                return
            for name, source in _sources(context, previous_only):
                try:
                    _capture(root, source, name, history_files(context))
                except OSError as exc:
                    logger.warning("无法归档游戏日志 %s: %s", source.name, exc)
            _prune(context)
    except Exception:
        logger.warning("游戏日志归档失败", exc_info=True)


def schedule_capture(api, profile_id, *, previous_only=False, external=False):
    def worker():
        try:
            context = getattr(api, "active_context", None)
            if getattr(context, "profile_id", None) != profile_id:
                context = api.profile_mgr.build_profile_context(profile_id)
            if context is not None:
                capture_logs(context, previous_only=previous_only)
                if not previous_only and not external:
                    from backend.managers.trial_lab import finish
                    finish(context)
                if not previous_only:
                    from backend.utils.event_bus import EventBus
                    EventBus.emit('runtime-issues-changed',dict(profile_id=profile_id))
        except Exception:
            logger.warning("无法为运行环境归档游戏日志", exc_info=True)

    threading.Thread(name="RimCrow-LogArchive", target=worker, daemon=True).start()
