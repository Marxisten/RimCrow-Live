"""Read-only Steam subscription history for RimWorld. All public times are Unix ms."""
import hashlib
import json
import os
import re
import tempfile
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from threading import RLock

# Steam writes the subscription date in English even on non-English Windows.
_MONTH = {name: i for i, name in enumerate('Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(), 1)}
_EVENT = re.compile(
    rb'^\[([0-9: -]{19})\]\s+\[AppID 294100\]\s+'
    rb'(?:Detected workshop change[^:]*:\s*)?'
    rb'(Subscribed to|added subscribed|Unsubscribed from|removing unsubscribed) item ([1-9]\d{0,19})\b'
    rb'(?:\s+@\s+([^\r\n]+))?'
)
_UNKNOWN = (0, '')
_REMOVED = 'removed'
_STEAM_FOLDER = re.compile(r'(?:^|[\\/])workshop[\\/]content[\\/]294100[\\/]([1-9]\d{0,19})[\\/]?$', re.I)


def _exact_ms(date):
    if date:
        try:
            _, month, day, clock, year = date.decode('ascii').split()
            hour, minute, second = map(int, clock.split(':'))
            return int(datetime(int(year), _MONTH[month], int(day), hour, minute, second).timestamp()) * 1000
        except (KeyError, OSError, ValueError, OverflowError):
            pass
    return 0


def _merge(events, line):
    if b'ubscribed' not in line:
        return
    match = _EVENT.match(line)
    if not match:
        return
    header, action, item, date = match.groups()
    try:
        seen = int(datetime.fromisoformat(header.decode('ascii')).timestamp()) * 1000
    except (ValueError, OverflowError, OSError):
        return
    wid = item.decode('ascii')
    last, stamp, source = events.get(wid, (0, 0, ''))
    if seen < last or seen <= 0:
        return
    if action in (b'Unsubscribed from', b'removing unsubscribed'):
        # Keep a tombstone so replaying an older rotated log cannot resurrect this date.
        events[wid] = (seen, 0, _REMOVED)
        return
    actual = _exact_ms(date)
    if actual > 0:
        events[wid] = (seen, actual, 'steam')
    elif not stamp:
        # Steam may repeatedly detect an existing subscription during sync.
        events[wid] = (seen, seen, 'observed')


def _fingerprint(path):
    try:
        st = path.stat()
        return st.st_ino, st.st_size, st.st_mtime_ns
    except OSError:
        return None


class SubscriptionHistory:
    """Cache only per-item dates and unsubscriptions, never full logs or account data."""

    def __init__(self, log, cache_dir):
        path = Path(log)
        self._logs = path.with_name('workshop_log.previous.txt'), path
        key = os.path.normcase(os.path.abspath(path)).encode('utf8', 'surrogatepass')
        self._file = Path(cache_dir) / f'workshop-dates-v1-{hashlib.sha256(key).hexdigest()[:20]}.json'
        self._lock = RLock()
        self._signature = None
        self._events = None
        self._dates = {}

    def _load(self):
        events = {}
        try:
            data = json.loads(self._file.read_text(encoding='utf8'))
            if isinstance(data, dict):
                for wid, row in data.items():
                    if not re.fullmatch(r'[1-9][0-9]{0,19}', wid) or not isinstance(row, list) or len(row) != 3:
                        continue
                    seen, stamp, source = row
                    if (type(seen) is int and type(stamp) is int and 0 < seen < 253402300800000
                            and 0 <= stamp < 253402300800000 and source in ('steam', 'observed', _REMOVED)
                            and (stamp == 0) == (source == _REMOVED)):
                        events[wid] = (seen, stamp, source)
        except (ValueError, OSError, RecursionError):
            pass
        return events

    def _save(self, events):
        tmp = None
        try:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile('w', encoding='utf8', dir=self._file.parent, delete=False) as f:
                tmp = Path(f.name)
                json.dump(events, f, separators=(',', ':'))
            os.replace(tmp, self._file)
        except OSError:
            if tmp:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass

    def read(self):
        with self._lock:
            signature = tuple(map(_fingerprint, self._logs))
            if self._signature == signature:
                return self._dates
            if self._events is None:
                self._events = self._load()
            merged = self._events.copy()
            complete = True
            for path, meta in zip(self._logs, signature):
                if meta is None:
                    continue
                try:
                    with path.open('rb') as stream:
                        for line in stream:
                            _merge(merged, line)
                except OSError:
                    complete = False
            if merged != self._events:
                self._save(merged)
            self._events = merged
            self._dates = {wid: (stamp, source) for wid, (_, stamp, source) in merged.items() if stamp}
            self._signature = signature if complete else None
            return self._dates


@lru_cache(maxsize=4)
def history_for(log, cache_dir):
    return SubscriptionHistory(log, cache_dir)


def _workshop_id(mod):
    value = str(mod.get('workshop_id') or '').strip()
    return value if value.isdecimal() and value != '0' else ''


def _steam_id(mod, declared):
    # Some published mods ship an unrelated PublishedFileId.txt. The Steam folder
    # is authoritative for dates, but must never change the identity used for saves.
    if mod.get('store') == 'workshop':
        match = _STEAM_FOLDER.search(str(mod.get('path') or ''))
        if match:
            return match[1]
    return declared


def _set_date(mod, date):
    mod['time_subscribed'], mod['subscription_time_source'] = date


def annotate(mods, dates):
    """Associate local copies only by a paired source or matching package and Workshop IDs."""
    local = []
    folders = {}
    for mod in mods:
        declared = _workshop_id(mod)
        variant = mod.get('coexist_workshop_variant')
        if variant:
            other = _workshop_id(variant)
            actual = _steam_id(variant, other)
            _set_date(variant, dates.get(actual, _UNKNOWN))
            if not declared or declared == other:
                _set_date(mod, dates.get(actual, _UNKNOWN))
                continue
        if mod.get('store') == 'workshop':
            actual = _steam_id(mod, declared)
            _set_date(mod, dates.get(actual, _UNKNOWN))
            if declared and mod.get('package_id'):
                key = (str(mod['package_id']).strip().lower(), declared)
                folders.setdefault(key, set()).add(actual)
        elif declared or 'time_subscribed' in mod:
            local.append((mod, declared))
    # The matrix delivers separate rows, in arbitrary order. Do not guess between forks.
    for mod, declared in local:
        key = (str(mod.get('package_id') or '').strip().lower(), declared)
        choices = folders.get(key, (declared,))
        _set_date(mod, dates.get(next(iter(choices)), _UNKNOWN) if len(choices) == 1 else _UNKNOWN)
