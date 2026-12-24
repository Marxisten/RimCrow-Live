"""Compact per-environment task receipts. No raw event text, command lines or paths."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import threading


RETRY_TYPES = {'steamcmd-download', 'steam-subscribe', 'steam-workshop-download'}
REASONS = {'unavailable', 'protected', 'request_failed', 'timeout', 'transfer', 'storage', 'auth', 'network', 'other'}


def _hash(value):
    return sha256(str(value).encode('utf-8')).hexdigest()


def _ids(values):
    return list(dict.fromkeys(str(v) for v in values or () if re.fullmatch(r'[1-9][0-9]{0,19}', str(v))))


def _reason(event):
    # Classify locally. Saving exception text can expose request data and credentials.
    detail = ' '.join(str(v or '') for v in (event.get('error_type'), event.get('error_code'),
        event.get('message'), (event.get('metrics') or {}).get('error'))).lower()
    for reason, tokens in [
        ('timeout', ('timeout', 'timed out', '超时')),
        ('auth', ('unauthorized', 'forbidden', '401 ', '认证失败', '未登录')),
        ('storage', ('disk full', 'permission denied', 'no space', '空间不足')),
        ('network', ('connection refused', 'connection reset', '连接失败', '网络错误')),
    ]:
        if any(word in detail for word in tokens):
            return reason
    return 'transfer' if event.get('type') in RETRY_TYPES else 'other'


class TaskHistory:
    def __init__(self, root):
        self.root = Path(root)
        self.lock = threading.RLock()
        self.retry_lock = threading.Lock()
        self.pending = {}

    def _path(self, profile):
        return self.root / (_hash(profile) + '.json')

    def _read(self, profile):
        path = self._path(profile)
        if not path.is_file():
            return []
        rows = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(rows, list):
            raise ValueError('Unreadable task history')
        return rows

    def _write(self, profile, rows):
        self.root.mkdir(exist_ok=True, parents=True)
        path = self._path(profile)
        temp = path.with_suffix('.tmp')
        temp.write_text(json.dumps(rows, separators=(',', ':')), encoding='utf-8')
        os.replace(temp, path)

    def list(self, profile, dismiss=None):
        with self.lock:
            rows = self._read(profile)
            if dismiss:
                rows = [row for row in rows if row['key'] != dismiss]
                self._write(profile, rows)
            return rows

    def busy_ids(self):
        with self.lock:
            return {wid for profile, targets in self.pending.values() for wid in targets}

    def record(self, event, profile):
        kind, status = event['type'], event['status']
        if not re.fullmatch(r'[a-z][a-z0-9-]{0,49}', kind) or not profile:
            return
        key = _hash((kind, event['id']))
        metrics = event.get('metrics') or {}
        targets = _ids(metrics.get('targets')) if kind.startswith('steam') else []
        with self.lock:
            owner, prior = self.pending.get(key, (profile, []))
            event['task_profile'] = owner
            if status not in {'success','failed','cancelled'}:
                if key not in self.pending or targets:
                    self.pending[key] = (owner, targets or prior)
                if len(self.pending) > 1024:
                    self.pending.pop(next(iter(self.pending)))
                return
            self.pending.pop(key, None)
            rows = self._read(owner)
            previous = next((r for r in rows if r['key'] == key), None)
            targets = targets or prior
            if previous and not targets and previous['total']:
                return
            completed = set(_ids(metrics.get('completed_targets')))
            failed = _ids(metrics.get('failed_targets'))
            if status == 'failed':
                failed = list(dict.fromkeys([*failed, *(v for v in targets if v not in completed)]))
            details = metrics.get('target_details') or {}
            reasons = {}
            for wid in failed:
                info = details.get(wid) or {}
                reason = info.get('failure_reason') or info.get('complete_reason')
                if reason in REASONS:
                    reasons[wid] = reason
            row = dict(key=key, type=kind, status=status, timestamp=event['timestamp'],
                       total=len(targets), completed=len(targets) if status == 'success' else len(completed),
                       failed=failed, reasons=reasons, reason=_reason(event) if status == 'failed' else '')
            # High-frequency scans cannot displace failed downloads.
            kept = [row]
            counts = {False: int(status != 'failed'), True: int(status == 'failed')}
            for item in rows:
                bucket = item['status'] == 'failed'
                if item['key'] != key and counts[bucket] < 100:
                    kept.append(item)
                    counts[bucket] += 1
            self._write(owner, kept)


def retry_missing(history, api, config, profile, key):
    """Re-run only the original operation for verified missing workshop IDs."""
    if not history.retry_lock.acquire(blocking=False):
        return None
    try:
        if getattr(api.active_context, 'profile_id', None) != profile:
            return None
        row = next((r for r in history.list(profile) if r['key'] == key), None)
        if not row or row['type'] not in RETRY_TYPES or row['status'] != 'failed':
            return None
        targets = _ids(row['failed'])
        if not targets:
            return None
        mode = row['type']
        client = mode != 'steamcmd-download'
        states = {}
        if client:
            for start in range(0, len(targets), 300):
                result = api.steam_mgr.query_workshop_item_states(targets[start:start+300])
                if not result.get('ready'):
                    return None
                states.update(result.get('states') or {})
        inventory = api.collection_resolve_load_order([{'workshop_id': wid} for wid in targets])
        data = inventory.get('data') or {}
        if inventory.get('status') != 'success' or data.get('profile_id') != profile:
            return None
        missing = {item['workshop_id'] for item in data['skipped'] if item['reason']=='missing'}
        folders = [Path(p) for p in (config.workshop_mods_path, config.self_mods_path, config.steamcmd_mods_path)
                   if p and Path(p).is_absolute()]
        known = api.steam_mgr.workshop_merged_data()
        busy = history.busy_ids()
        skipped, selected = {}, []
        for wid in targets:
            item = states.get(wid) or {}
            local = known.get(wid) or {}
            if row['reasons'].get(wid) == 'unavailable':
                skipped[wid] = 'unavailable'
            elif wid in busy or item.get('is_downloading') or item.get('is_download_pending'):
                skipped[wid] = 'busy'
            elif (wid not in missing or item.get('is_installed') or local.get('is_installed')
                  or any(os.path.lexists(root / wid) for root in folders)):
                skipped[wid] = 'existing'
            elif client and item.get('is_subscribed') is None:
                skipped[wid] = 'unknown'
            elif mode != 'steam-workshop-download' and (local.get('is_subscribed') or item.get('is_subscribed')):
                skipped[wid] = 'subscribed'
            else:
                selected.append(wid)
        if getattr(api.active_context, 'profile_id', None) != profile:
            return None
        task_id = ''
        if selected:
            if mode == 'steamcmd-download':
                started = api.steamcmd_download(selected)
                if started.get('status') == 'success':
                    task_id = (started.get('data') or {}).get('task_id')
            elif mode == 'steam-subscribe':
                task_id = api.steam_mgr.subscribe_items(selected)
            else:
                task_id = api.steam_mgr.download_items_via_steamworks_task(selected)
            if not task_id:
                return None
        return {'retried': selected, 'skipped': skipped, 'task_id': task_id}
    finally:
        history.retry_lock.release()
