"""Single-launch trial lists and local, per-profile diagnostic results."""
from contextvars import ContextVar
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import uuid

from backend.managers.game_log_archive import history_files
from backend.managers.log_delta import compare
from backend.managers.order_workspace import _read, _tokens
from backend.utils.logger import logger

TRIAL = ContextVar('rimcrow_trial', default=None)
_LOCK = threading.RLock()


def _path(context):
    root = Path(context.backup_dir)
    path = root / "RimCrow_Trials.json"
    if not root.is_absolute() or path.is_symlink():
        raise ValueError("排错记录目录不可用")
    return path


def _load(context):
    path = _path(context)
    if path.exists():
        info = json.loads(path.read_text(encoding="utf8"))
        if info["profile"] != context.profile_id or not isinstance(info["runs"], list):
            raise ValueError("排错记录与当前环境不符")
        return info
    return {"profile": context.profile_id, "runs": [], "draft": None}


def launch_snapshots(context):
    """Only used in-process, so local paths/file fingerprints never reach the webview."""
    with _LOCK:
        try:
            return _load(context)["runs"]
        except (ValueError, KeyError, TypeError, OSError):
            return []


def _save(context, data):
    path = _path(context)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf8", dir=path.parent, delete=False) as tmp:
        json.dump(data, tmp, ensure_ascii=False, separators=(',', ':'))
        tmp.flush()
        os.fsync(tmp.fileno())
    try:
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def validate(base, test):
    base, test = _tokens(base), _tokens(test)
    keep = set(test)
    if 'ludeon.rimworld' not in keep or len(keep) != len(test) or [t for t in base if t in keep] != test:
        raise ValueError('试跑清单必须完整保留本体，且只能从稳定清单中暂时移除项目')
    if any(t not in keep and (t.startswith('ludeon.rimworld.') or t in ('rmm.companion','rimcrow.companion'))
           for t in base):
        raise ValueError('不能移除官方或管理器辅助项')
    return test


def edit(manager, action, data):
    ctx = manager.context
    with _LOCK:
        lab = _load(ctx)
        if action == 'draft':
            base = _read(manager.platform_path)
            if not base or base != data['base']:
                raise ValueError('平台清单已改变，请重新选择试跑项目')
            report_id = data.get('report_id')
            prior = lab.get('draft') or {}
            same_draft = not report_id and prior.get('base')==base and prior.get('ids')==data['ids']
            if same_draft:
                report_id = prior.get('report_id')
            if data.get('report_id') and lab.get('draft') and lab['draft']['token'] != data.get('previous'):
                raise ValueError('已有其他试跑清单，请先确认是否替换')
            lab['draft'] = dict(ids=validate(base, data['ids']), base=base, token=uuid.uuid4().hex, date=time.time())
            if report_id:
                lab['draft']['report_id'] = report_id
                if data.get('minimum') or (same_draft and prior.get('minimum')):
                    lab['draft']['minimum'] = data.get('minimum') or prior.get('minimum')
        elif action == 'discard':
            lab['draft'] = None
        elif action == 'verdict':
            run = next((r for r in lab['runs'] if r['id']==data['id']), None)
            if not run or data['value'] not in ('passed','failed','unknown'):
                raise ValueError('试跑记录已改变')
            run['verdict'] = data['value']
        elif action != 'inspect':
            raise ValueError('未知排错操作')
        if action != 'inspect':
            _save(ctx, lab)
            if action == 'verdict' and run.get('report_id'):
                try:
                    from backend.managers.diagnosis_history import on_verdict
                    on_verdict(ctx, run)
                except Exception:
                    logger.warning('无法回写诊断结论', exc_info=True)
        runs = [{k:v for k,v in row.items() if k != 'files'} for row in lab['runs']]
        logs = [{k:v for k,v in item.items() if k!='path'} for item in history_files(ctx)]
        return dict(draft=lab['draft'], runs=runs, logs=logs)


def trial_ids(manager, request):
    with _LOCK:
        draft = _load(manager.context)['draft']
        base = _read(manager.platform_path)
        if (not draft or not base or request['profile'] != manager.context.profile_id
                or request['token'] != draft['token'] or base != draft['base']):
            raise ValueError('试跑计划已过期，请重新检查')
        if draft.get('minimum'):
            from backend.managers.diagnosis_history import recheck_minimum
            recheck_minimum(manager,draft)
        return validate(base, draft['ids'])


def start(manager, mods, trial=None, *, token=None):
    ctx = manager.context
    with _LOCK:
        lab = _load(ctx)
        ids = trial if trial is not None else _read(manager.platform_path)
        if not ids:
            return
        files = {}
        for mod in mods:
            pid = str(mod.get('package_id') or '').lower()
            files[pid + ('_steam' if mod.get('store') == 'workshop' else '')] = [
                str(mod.get(k) or '') for k in ('path_hash', 'version', 'file_modify_time', 'file_size', 'local_version_id')]
            other = mod.get('coexist_workshop_variant')
            if other:
                files[pid+'_steam'] = [str(other.get(k) or '') for k in
                                       ('path_hash', 'version', 'file_modify_time', 'file_size', 'local_version_id')]
        snapshots = {t:files.get(t) or files.get(t+'_steam') for t in ids}
        run = dict(id=uuid.uuid4().hex, date=time.time(), trial=trial is not None, ids=ids, files=snapshots,
                   verdict='unknown', logs=[], before=[r['name'] for r in history_files(ctx)])
        if trial is not None:
            run['base'] = _read(manager.platform_path)
            draft = lab.get('draft') or {}
            if token and token == draft.get('token') and draft.get('ids') == trial:
                run['report_id'] = draft.get('report_id')
        else:
            try:
                from backend.managers.diagnosis_history import tracking
                run['report_id'] = tracking(ctx)
            except Exception:
                logger.warning('未取得待验证报告', exc_info=True)
        lab['runs'] = [run] + lab['runs'][:19]
        _save(ctx, lab)


def finish(ctx, *, external=False):
    """Associate only files created by this launch. Archive-only sessions stay unassigned."""
    with _LOCK:
        lab = _load(ctx)
        current = lab['runs'][0] if lab['runs'] else None
        if external or not current or current.get('ended'):
            return
        logs = history_files(ctx)
        current['logs'] = [r['name'] for r in logs if r['name'] not in current['before']
                           and Path(r['path']).stat().st_mtime >= current['date']-1]
        current['ended'] = time.time()
        _save(ctx, lab)
    try:
        from backend.managers.diagnosis_history import bind_runtime_reports
        bind_runtime_reports(ctx,current,logs)
    except Exception:
        logger.warning('无法关联游戏运行期间的诊断报告',exc_info=True)
    if current.get('report_id'):
        try:
            from backend.managers.diagnosis_history import on_finish
            on_finish(ctx, current, logs)
        except Exception:
            logger.warning('本次报告无法自动比较，请核对试跑记录', exc_info=True)
    for family in ('Player.log','RimCrow_Realtime.log'):
        rows = sorted((row for row in logs if row['original']==family), key=lambda row: Path(row['path']).stat().st_mtime_ns, reverse=True)
        if len(rows)<2 or rows[0]['name'] not in current['logs']:
            continue
        try:
            report = compare(rows[1]['path'], rows[0]['path'])
            with _LOCK:
                lab = _load(ctx)
                row = next((r for r in lab['runs'] if r['id']==current['id']), None)
                if row:
                    row.setdefault('summary', {})[family] = report['counts']
                    _save(ctx, lab)
        except Exception:
            logger.warning("日志对比未完成，可在排错页手动重试", exc_info=True)


def delta(ctx, data):
    files = {r['name']:r for r in history_files(ctx)}
    old, new = data['old'], data['new']
    if old not in files or new not in files or old == new or files[old]['original'] != files[new]['original']:
        raise ValueError("请选择同类日志中的两次不同归档")
    with _LOCK:
        runs = _load(ctx)['runs']
        a,b = (next((r for r in runs if key in r['logs']), None) for key in (old,new))
    result = compare(files[old]['path'],files[new]['path'],data.get('mode',''),data.get('query',''),data.get('page',1))
    if a and b:
        result.update(before=a['ids'], after=b['ids'], updated=[
            t for t in b['ids'] if a['files'].get(t) and b['files'].get(t) and a['files'][t]!=b['files'][t]])
    return result
