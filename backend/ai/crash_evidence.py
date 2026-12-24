"""Join a Waylith crash to its exact Player.log. Never unpack dumps or forward machine details."""
from functools import lru_cache
import hashlib
from pathlib import Path
import re
import zipfile
import zlib

from backend.utils.logger import logger

_ARCHIVE = re.compile(r'\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}\.zip', re.I)
_CODE = re.compile(r'^\s*Exception\s+(0x[a-fA-F0-9]{8})\s*$', re.I)
_NATIVE = re.compile(r'^\s*at\s+([\w.-]{1,100}\.dll)\+(0x[a-fA-F0-9]{1,16})\s*$', re.I)
_FRAME = re.compile(r'^\s*at\s+([\w.+$\x60<>]{2,220})(?:\s|\[|\(|$)')
_MAX_LOG = 512 * 1024 * 1024
_MAX_SUMMARY = 64 * 1024


def crash_sources(context, filepath):
    """Bound the search and include revisions in both caches. A ZIP can finish writing late."""
    path = Path(filepath)
    if path.name.lower() not in ('player.log', 'player-prev.log'):
        return ()
    roots = set()
    user = getattr(context, 'user_data_path', None)
    if user and Path(user).is_absolute():
        roots.add(Path(user))
    if path.parent.name.lower() == 'logs':
        roots.add(path.parent.parent)
    elif path.parent.parent.name == 'game-log-history':
        from backend.managers.mgr_game import GameManager
        for name in GameManager.get_default_player_log_paths('Player.log', game_version=getattr(context, 'game_version', '')):
            parent = Path(name).parent
            roots.add(parent.parent if parent.name.lower() == 'logs' else parent)
    else:
        roots.add(path.parent)
    archives = []
    for root in roots:
        folder = root/'Crashes'
        try:
            if folder.is_symlink() or not folder.is_dir() or folder.resolve() != root.resolve()/folder.name:
                continue
            for file in folder.iterdir():
                if not _ARCHIVE.fullmatch(file.name) or file.is_symlink() or not file.is_file():
                    continue
                stat = file.stat()
                if 0 < stat.st_size <= 2*_MAX_LOG and file.resolve() == folder.resolve()/file.name:
                    archives.append((file, stat.st_mtime_ns, stat.st_size, stat.st_ino))
        except (OSError, RuntimeError):
            continue
    if not archives:
        return ()
    try:
        modified = path.stat().st_mtime_ns
    except OSError:
        return ()
    return tuple(sorted(archives, key=lambda a: (abs(a[1]-modified), a[0]))[:12])


def _extract(summary):
    lines = summary.decode('utf-8-sig','replace').splitlines()
    code, frames, module, start = '', [], '', 0
    for n, line in enumerate(lines[:120], 1):
        if not code:
            if m := _CODE.fullmatch(line):
                code = '0x'+m[1][2:].upper()
                start = n
            continue
        if not frames and (m := _NATIVE.fullmatch(line)):
            start = n
            module = m[1]
            frames.append(module+'+'+m[2])
        elif m := _FRAME.match(line):
            frames.append(m[1])
        elif line.strip():
            break
        if len(frames) >= 12:
            break
    if code and frames:
        return dict(code=code, module=module, frames=frames, source_line=start)


@lru_cache(maxsize=32)
def _match(path, revision, sources):
    size = revision[0]
    if not 0 < size <= _MAX_LOG:
        return None
    digest = None
    remaining = 2*_MAX_LOG
    for file, *_ in sources:
        try:
            with zipfile.ZipFile(file) as z:
                names = z.namelist()
                if (len(names)>64 or names.count('Player.log') != 1 or names.count('summary.txt') != 1
                        or z.getinfo('Player.log').file_size != size
                        or z.getinfo('summary.txt').file_size > _MAX_SUMMARY):
                    continue
                if any(z.getinfo(n).compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                       or z.getinfo(n).flag_bits & 1 for n in ('Player.log', 'summary.txt')):
                    continue
                remaining -= size
                if remaining < 0:
                    break
                if digest is None:
                    with path.open('rb') as stream:
                        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
                with z.open('Player.log') as stream:
                    if hashlib.file_digest(stream, 'sha256').hexdigest() != digest:
                        continue
                info = _extract(z.read('summary.txt'))
                if info:
                    return dict(info, log_sha256=digest, time=file.stem[:10]+' '+file.stem[11:].replace('-', ':'))
        except (OSError, ValueError, RuntimeError, EOFError, zipfile.BadZipFile, zlib.error):
            continue


def crash_block(context, filepath):
    """Line zero is reserved internally for this independent source. It is never a Player.log line."""
    path = Path(filepath)
    try:
        sources = crash_sources(context, path)
        if not sources or path.is_symlink():
            return None
        stat = path.stat()
        info = _match(path, (stat.st_size, stat.st_mtime_ns, stat.st_ino), sources)
        if not info:
            return None
        message = f"summary.txt:{info['source_line']} · Exception {info['code']} · {info['frames'][0]}"
        return dict(level='FATAL', event='fatal_exit', timestamp=info['time'], message=message,
                    crash=dict(info, frames=info['frames'][:]), count=1, raw_lines=[0], details='')
    except Exception as exc:
        logger.debug('[日志溯源] 跳过不可读的崩溃摘要 %s', type(exc).__name__)


def match_crash(row, owners, library):
    info = row['crash']
    module = info['module'].lower().removesuffix('.dll')
    native = owners.assemblies.get(module)
    ids, managed = [native], []
    for symbol in info['frames'][1 if module else 0:]:
        if symbol.startswith(('ILStubClass.', 'System.', 'Microsoft.', 'DynamicClass.')):
            continue
        managed.append(owners.frame_owner(symbol+'.'))
    ids.extend(managed)
    # A wrapper lower in the trace, a shared library or a similar name is insufficient.
    if native and managed and managed[0] == native and native in library:
        row['crash_owner'] = native
    ids = list(dict.fromkeys(p for p in ids if p in library))[:6]
    row['matched_mods'] = [dict(package_id=p, name=str(library[p].get('name') or p)[:120]) for p in ids]
