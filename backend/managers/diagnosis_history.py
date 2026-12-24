"""Local, per-profile report archive. All UI operations use opaque IDs or enumerated log names."""
from collections import Counter
from copy import deepcopy
from contextlib import contextmanager
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import sqlite3
import time
import uuid

from backend.ai.diagnosis_report import (
    ReportError, make_cards, parse_document, portable, root_lines, validate_hints, verify_hints,
)
from backend.ai.log_issue_cards import enrich_issues, _pid, _text
from backend.ai.log_graph import classify_impact
from backend.managers import trial_lab, log_delta, runtime_issues
from backend.managers.diagnosis_trial import with_graph, validate_minimum, _warnings
from backend.managers.mgr_game_logs import LogCondenser
from backend.managers.order_workspace import _read
from backend.utils.logger import logger

LIMIT = 40
_ROOTS = 80


def _dump(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':'))


def _db(ctx):
    root = Path(ctx.backup_dir)
    path = root/'RimCrow_Diagnoses.sqlite3'
    if not root.is_absolute() or path.is_symlink() or path.resolve() != root.resolve()/path.name:
        raise ReportError('诊断记录目录不可用。')
    return path


@contextmanager
def _session(ctx):
    path = _db(ctx)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=8)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            conn.execute('''CREATE TABLE IF NOT EXISTS reports(
                id TEXT PRIMARY KEY, profile TEXT, filename TEXT, source TEXT, created REAL,
                n INTEGER, tracking INTEGER, payload TEXT, baseline TEXT)''')
            conn.execute('BEGIN IMMEDIATE')
            yield conn
    finally:
        conn.close()


def _get(conn, ctx, key):
    row = conn.execute('SELECT payload, tracking FROM reports WHERE profile=? AND id=?',
                       (ctx.profile_id, key)).fetchone()
    if not row:
        raise ReportError('诊断报告已过期或不属于当前环境。')
    return dict(json.loads(row['payload']), tracking=bool(row['tracking']))


def _update(conn, record):
    conn.execute('UPDATE reports SET payload=? WHERE id=? AND profile=?',
                 (_dump(record), record['id'], record['profile']))


def _index(ctx, reader):
    with _session(ctx) as conn:
        rows = conn.execute('SELECT id, filename, source, created, n, tracking FROM reports '
                            'WHERE profile=? ORDER BY created DESC', (ctx.profile_id,))
        history = [dict(row) for row in rows]
    logs = [{k:row[k] for k in ('name','mtime','archived','size') if k in row} for row in reader.get_log_files()]
    return dict(history=history, logs=logs)


def _stamp(path):
    stat = Path(path).stat()
    return stat.st_size, stat.st_mtime_ns, stat.st_ino


@lru_cache(maxsize=32)
def _sha(path, stamp):
    with open(path, 'rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _family(name):
    return 'RimCrow_Realtime.log' if 'Realtime' in name else 'Player.log'


def _find(reader, filename, digest=''):
    files = reader.get_log_files()
    for item in sorted(files, key=lambda r:r['name']!=filename):
        name = item['name']
        if name!=filename and not (digest and item.get('original')==_family(filename)
                                   and '-'+digest[:16]+'_' in name):
            continue
        path = item.get('path')
        if path and Path(path).is_file() and not Path(path).is_symlink():
            stamp = _stamp(path)
            if not digest or _sha(path,stamp)==digest:
                return name, path, stamp
    raise ReportError('找不到匹配的游戏日志，文件可能已轮换。历史报告仍保留证据节选。')


def _report_file(reader,report):
    try:
        return _find(reader,report['filename'],report['log_sha256'])
    except ReportError:
        final = (report.get('launch') or {}).get('final_digest')
        if not final:
            raise
        return _find(reader,report['filename'],final)


def _select(rows, hints):
    """Preserve child counts even when only the first roots are shown."""
    parents = root_lines(rows)
    if hints:
        selected = {parents.get(i['target_line'], i['target_line']) for i in hints}
        if any(r.get('event')=='mods_reset' and r['target_line'] in selected for r in rows):
            selected.update(r['target_line'] for r in rows if r.get('event') in
                            ('recipe_parent','recovery_exception','fatal_exit'))
    else:
        roots = [r for r in rows if r['target_line'] not in parents]
        roots.sort(key=lambda r:(r.get('event') not in ('fatal_exit','recipe_parent','mods_reset','recovery_exception'),
                   {100:0,80:1}.get(classify_impact(r)[0],2),r['level'] not in ('ERROR','EXCEPTION','FATAL'),
                   not r.get('event'), -r['repeat_count'], not (r.get('ref') or r.get('suspect_mods')),
                   r['target_line']))
        # Retain representative warnings, including draw callers, even on a noisy startup.
        warning = [r for r in roots if r['level'] in ('WARNING','WARN')][:10]
        selected = {r['target_line'] for r in warning}
        for r in roots:
            if len(selected)>=_ROOTS:
                break
            selected.add(r['target_line'])
    return [r for r in rows if parents.get(r['target_line'], r['target_line']) in selected]


def _annotate(ctx, rows, path, base):
    from backend.ai.log_def_evidence import snapshot_assets
    from backend.database.dao import ModDAO
    assets = ModDAO.get_profile_mods(ctx)
    counts = Counter(_pid(m.get('package_id')) for m in assets)
    inventory = []
    workshop = {_pid(t) for t in base if t.lower().endswith('_steam')}
    for mod in assets:
        pid = _pid(mod.get('package_id'))
        if not pid or counts[pid]!=1 or mod.get('has_package_conflict'):
            continue
        if pid in workshop and mod.get('coexist_workshop_variant'):
            mod = mod['coexist_workshop_variant']
        if mod.get('path') and not mod.get('disabled') and mod.get('state','present')=='present' and not mod.get('isMissing'):
            inventory.append(mod)
    parents = root_lines(rows)
    roots = [r for r in rows if r['target_line'] not in parents]
    # Only assign identities to a bounded number of follow-on callers. A positive match
    # will get a separate, non-actionable row linked back to the failed launch.
    roots.extend([r for r in rows if r.get('event')=='after_reset' and r['target_line'] in parents][:64])
    positions = {}
    if any(r.get('assemblies') for r in roots):
        _, snapshot = snapshot_assets(ctx, path)
        positions = {m['package_id']:m['position'] for m in snapshot}
    enrich_issues(roots, inventory, ctx.game_version, positions=positions, limit=len(roots))
    return assets


def _canonical_hints(rows, hints, path):
    # An assistant selection may point to the repeated occurrence instead of the representative.
    # Verify both its exact physical message and its Ref before resolving to a preceding group.
    lines = {row['target_line']:row for row in rows}
    hints = [{k:v for k,v in h.items() if not k.startswith('_')} for h in hints]
    pending = {item['target_line']:item for item in hints if item['target_line'] not in lines}
    if not pending:
        return hints
    from backend.ai.player_incident import ref_id
    result = {}
    for line,level,_,message,details,_ in log_delta._records(path):
        if line not in pending:
            continue
        ref = ref_id(dict(details=details,message=message))
        matches = [row for row in rows if row['level']==level and ref and row.get('ref')==ref
                   and _text(row['message_preview'],500)==_text(message,500)]
        if len(matches)==1:
            result[line] = dict(pending[line],target_line=matches[0]['target_line'])
        pending.pop(line)
        if not pending:
            break
    if pending and 'Realtime' not in Path(path).name:
        # Reports commonly cite the concrete missing type or the stack instead of its header.
        # Accept only text actually present on that physical continuation line.
        from backend.ai.player_incident import EXCEPTION_LINE, TYPE_FAILURE
        parent = None
        last = max(pending)
        with open(path,encoding='utf-8-sig',errors='replace') as stream:
            for n,raw in enumerate(stream,1):
                if n>last:
                    break
                if n in lines:
                    parent = lines[n]
                    continue
                if not parent or not raw.strip():
                    continue
                if not (raw.startswith((' ','\t','at ','[Ref ','(Filename:')) or EXCEPTION_LINE.match(raw)
                        or (TYPE_FAILURE in parent['message_preview'] and raw.startswith((
                            'Could not load type ','Could not load file or assembly ')))):
                    parent = None
                    continue
                hint = pending.get(n)
                quote = _text((hint or {}).get('evidence'),500)
                if quote and quote in _text(raw,3000):
                    result[n] = dict(hint,target_line=parent['target_line'],_verified_line=n,_verified_text=quote,
                                     evidence=parent['message_preview'])
    return [result.get(item['target_line'],item) for item in hints]


def _create(manager, reader, action, data):
    ctx = manager.context
    hints = []
    digest = ''
    if action=='import':
        doc = parse_document(data.get('text'))
        if doc.get('profile',ctx.profile_id) != ctx.profile_id:
            raise ReportError('报告来自另一个环境，请切换后再导入。')
        hints = doc['issues']
        filename = doc['filename']
        digest = doc.get('log_sha256','')
    else:
        filename = data.get('filename')
        if action=='assistant':
            hints = data.get('issues')
            validate_hints(hints)
            digest = next((h['log_sha256'] for h in hints if h['target_line']==0), '')
    name, path, stamp = _find(reader, filename, digest)
    if not stamp[0]:
        raise ReportError('日志为空。')
    base = _read(manager.platform_path) or []
    condensed = LogCondenser.report_groups(reader, path)
    if not condensed:
        raise ReportError('日志没有有效的记录。')
    all_rows = [r for r in condensed['errors'] if (r.get('target_line') or r.get('event')=='fatal_exit') and
                r.get('level') in ('ERROR','EXCEPTION','FATAL','WARN','WARNING')]
    if not all_rows:
        raise ReportError('这份日志没有可分析的错误或警告。')
    if hints:
        hints = _canonical_hints(all_rows,hints,path)
    verify_hints(all_rows, hints, action=='import' and bool(digest))
    rows = deepcopy(_select(all_rows, hints))
    assets = _annotate(ctx, rows, path, base)
    cards = make_cards(rows, hints, base)
    if not cards:
        raise ReportError('没有可对应到本地日志的问题。')
    groups, _ = log_delta.summarize(path)
    keys = {g['line']:k for k,g in groups.items()}
    refs = {ref:k for k,g in groups.items() for ref in g['refs']}
    for card in cards:
        for item in [card,*card['children']]:
            item['key'] = keys.get(item['target_line']) or refs.get(item.get('ref',''),'')
    sha = _sha(path, stamp)
    if _stamp(path)!=stamp or base!=(_read(manager.platform_path) or []):
        raise ReportError('读取期间日志或清单已改变，请在游戏退出后重试。')
    total = len(all_rows) + condensed.get('omitted_group_count',0)
    repeats = sum(r['repeat_count'] for r in rows)
    report = dict(id=uuid.uuid4().hex, profile=ctx.profile_id, filename=name, created=time.time(),
                  log_sha256=sha, source='agent' if action=='import' else action, base=base,
                  issues=cards, actions=[], checks=[], tracking=False,
                  totals=dict(groups=total, omitted=total-len(rows), repeats=repeats,
                              omitted_repeats=max(0,condensed['total_repeat_count']-repeats)))
    baseline = {k:r['count'] for k,r in groups.items()}
    report = with_graph(manager, report, assets)
    graph = report.pop('graph')
    try:
        runtime_issues.capture(ctx,reader,report,path)
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        logger.warning('本次日志未能核对启动清单，保留原诊断报告。')
    with _session(ctx) as conn:
        conn.execute('INSERT INTO reports VALUES (?,?,?,?,?,?,?,?,?)',
                     (report['id'],ctx.profile_id,name,report['source'],report['created'],len(cards),0,
                      _dump(report),_dump(baseline)))
        conn.execute('DELETE FROM reports WHERE profile=? AND tracking=0 AND id NOT IN '
                     '(SELECT id FROM reports WHERE profile=? ORDER BY created DESC LIMIT ?)',
                     (ctx.profile_id,ctx.profile_id,LIMIT))
    if report['source'] in ('assistant','agent'):
        from backend.utils.event_bus import EventBus
        EventBus.emit('runtime-issues-changed',dict(profile_id=ctx.profile_id))
    return dict(report,graph=graph)


def _action(ctx, key, kind, ids):
    with _session(ctx) as conn:
        r = _get(conn,ctx,key)
        known = {m['package_id'] for c in r['issues'] for m in c['mods'] if m['package_id']}
        if (kind not in ('trial','disable','order') or not isinstance(ids,list) or not ids
                or any(not isinstance(t,str) or _pid(t) not in known for t in ids)):
            raise ReportError('该操作与当前报告不符。')
        r['actions'] = [dict(date=time.time(),kind=kind,ids=ids)] + r['actions'][:99]
        _update(conn,r)
        return r


def _runtime_index(ctx,reader):
    path = _db(ctx)
    if not path.exists():
        return dict(profile=ctx.profile_id,rows=[],unverified=0)
    conn = sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=2)
    try:
        records = conn.execute("SELECT payload FROM reports WHERE profile=? AND source IN ('assistant','agent') "
                               "ORDER BY created DESC LIMIT ?",(ctx.profile_id,LIMIT+1)).fetchall()
    finally:
        conn.close()
    reports = []
    for raw, in records:
        try:
            record = json.loads(raw)
            if record.get('profile')==ctx.profile_id and record.get('source') in ('assistant','agent'):
                reports.append(record)
        except (ValueError,AttributeError,RecursionError):
            continue
    result = runtime_issues.collect(reports,runtime_issues.launches(ctx),reader.get_log_files(),
                                    list(_warnings(ctx)))
    return dict(profile=ctx.profile_id,**result)


def dispatch(manager, reader, action, data):
    ctx = manager.context
    if action=='runtime_issues':
        return _runtime_index(ctx,reader)
    if action=='index':
        return _index(ctx,reader)
    if action in ('import','local','assistant'):
        return _create(manager, reader, action, data)
    key = data.get('id')
    if action=='record' and data.get('kind') in ('disable','order'):
        return with_graph(manager,_action(ctx,key,data.get('kind'),data.get('ids')))
    with _session(ctx) as conn:
        r = _get(conn,ctx,key)
        if action=='track':
            conn.execute('UPDATE reports SET tracking=0 WHERE profile=?', (ctx.profile_id,))
            r['tracking'] = not r['tracking']
            conn.execute('UPDATE reports SET tracking=? WHERE id=?',(int(r['tracking']),key))
    if action in ('read','track'):
        if action=='read' and data.get('runtime'):
            try:
                r['verified_log'] = _report_file(reader,r)[0]
            except (OSError,ReportError):
                r['verified_log'] = ''
        return with_graph(manager,r)
    if action=='save':
        from backend.managers.mgr_files import FileManager
        destination = FileManager.save_file_dialog(
            default_filename=f"RimCrow-Diagnosis-{key[:8]}.json",file_types=('JSON (*.json)',))
        if not destination:
            return dict(saved=False)
        path = Path(destination)
        if not path.suffix:
            path = path.with_suffix('.json')
        if path.suffix.lower()!='.json' or path.is_symlink() or path.exists():
            raise ReportError('请选择新的 JSON 文件名，原文件已保留。')
        payload = _dump(portable(r))
        with path.open('x',encoding='utf8') as stream:
            stream.write(payload)
        return dict(saved=True)
    if action=='export':
        return portable(r)
    if action=='context':
        if data.get('line')==0:
            raise ReportError('崩溃摘要来自匹配的崩溃包，请在问题依据中查看。')
        name,path,stamp = _report_file(reader,r)
        item = next((i for c in r['issues'] for i in [c,*c['children']] if i['target_line']==data.get('line')),None)
        if not item:
            raise ReportError('该行不在报告中。')
        result = log_delta.context_lines(reader,name,item['target_line'],item['ref'],exact=True)
        if stamp!=_stamp(path):
            raise ReportError('读取期间日志发生变化。')
        return result
    if action=='minimum_trial':
        ids=trial_lab.validate(r['base'],data.get('ids') or [])
        scope=data.get('scope','plan')
        removed=validate_minimum(manager,r,data.get('base'),ids,scope)
        draft=trial_lab.edit(manager,'draft',dict(base=r['base'],ids=ids,report_id=key,
                             minimum=scope,previous=data.get('previous')))['draft']
        _action(ctx,key,'trial',removed)
        return draft
    if action=='trial':
        if not r['base'] or r['base']!=data.get('base'):
            raise ReportError('已保存清单发生变化，请重新生成建议。')
        ids = trial_lab.validate(r['base'],data['ids'])
        retained = set(ids)
        removed = [t for t in r['base'] if t not in retained]
        allowed = {m for c in r['issues'] for m in c['trial']}
        if not removed or not all(_pid(t) in allowed for t in removed):
            raise ReportError('试跑只能暂时移除已核对的候选项。')
        draft = trial_lab.edit(manager,'draft',dict(base=r['base'],ids=ids,report_id=key,
                              previous=data.get('previous')))['draft']
        _action(ctx,key,'trial',removed)
        return draft
    raise ReportError('未知的诊断操作。')


def recheck_minimum(manager,draft):
    with _session(manager.context) as conn:
        report=_get(conn,manager.context,draft['report_id'])
    validate_minimum(manager,report,draft['base'],draft['ids'],draft['minimum'])


def _compare(r, run, file, baseline):
    after, _ = log_delta.summarize(file['path'])
    added = after.keys()-baseline.keys()
    counts = dict(new=len(added), persistent=len(after.keys() & baseline.keys()), gone=len(baseline.keys()-after.keys()))
    outcomes = {}
    for card in r['issues']:
        for item in [card,*card['children']]:
            key = item.get('key')
            if key and key in baseline:
                hit = after.get(key)
                outcomes[str(item['target_line'])] = dict(status='persistent' if hit else 'gone',
                    old=baseline[key], new=hit['count'] if hit else 0, line=hit['line'] if hit else None)
    new_items = sorted((after[k] for k in added),key=lambda a:(a['level']!='ERROR',a['line']))[:12]
    prior, now = set(r['base']), set(run['ids'])
    old_common = [t for t in r['base'] if t in now]
    new_common = [t for t in run['ids'] if t in prior]
    return dict(run=run['id'], date=run['ended'], trial=run['trial'], filename=file['name'], outcomes=outcomes,
                removed=[t for t in r['base'] if t not in now], added=[t for t in run['ids'] if t not in prior],
                reordered=old_common!=new_common, counts=counts, verdict=run['verdict'],
                new_items=[{k:item[k] for k in ('level','line','message','count','ref')} for item in new_items])


def tracking(ctx):
    if _db(ctx).exists():
        with _session(ctx) as conn:
            row = conn.execute('SELECT id FROM reports WHERE profile=? AND tracking=1',(ctx.profile_id,)).fetchone()
            return row['id'] if row else None


def _readable(file):
    # Never promote a truncated/empty JSON record to evidence of a clean run.
    from backend.utils.player_log import PLAYER_HEADER
    with open(file['path'],encoding='utf-8-sig',errors='replace') as stream:
        for raw in stream.read(1024*1024).splitlines():
            if file['original']=='RimCrow_Realtime.log':
                try:
                    entry = json.loads(raw)
                except (ValueError,RecursionError):
                    continue
                if isinstance(entry,dict) and entry.get('message') and entry.get('level'):
                    return True
            elif PLAYER_HEADER.match(raw) or raw.startswith(('RimWorld ','Log file contents:', 'Initialize engine version:')):
                return True
    return bool(log_delta.summarize(file['path'])[0])


def bind_runtime_reports(ctx,run,logs):
    """Keep the original excerpt, score and digest. Only add the verified final archive reference."""
    if not _db(ctx).exists() or not run.get('logs'):
        return
    with _session(ctx) as conn:
        records = conn.execute("SELECT payload FROM reports WHERE profile=? AND created>=? "
                               "AND source IN ('assistant','agent')",(ctx.profile_id,run['date'])).fetchall()
    for raw, in records:
        try:
            record = json.loads(raw)
            launch = runtime_issues.completed_launch(record,run,logs)
            if not launch:
                continue
            with _session(ctx) as conn:
                current = _get(conn,ctx,record['id'])
                if current.get('pending_launch')==record['pending_launch']:
                    current['launch'] = launch
                    current.pop('pending_launch')
                    _update(conn,current)
        except (ValueError,TypeError,KeyError,AttributeError,OSError):
            logger.warning('无法确认本次运行的日志来源，未关联到归档。')


def on_finish(ctx, run, logs):
    """Match the chosen report to its own run, never the two nearest timestamps."""
    key = run.get('report_id')
    if not key:
        return
    with _session(ctx) as conn:
        r = _get(conn,ctx,key)
        baseline = json.loads(conn.execute('SELECT baseline FROM reports WHERE id=?',(key,)).fetchone()[0])
    files = [f for f in logs if f['name'] in run['logs'] and f['original']==_family(r['filename'])]
    check = None
    try:
        if len(files)==1 and _readable(files[0]):
            check = _compare(r,run,files[0],baseline)
    except (OSError,ValueError):
        logger.warning('本次归档不完整，未生成对比。')
    with _session(ctx) as conn:
        r = _get(conn,ctx,key)
        if not any(c['run']==run['id'] for c in r['checks']):
            if check:
                r['checks'] = [check] + r['checks'][:19]
            else:
                missed = dict(date=run['ended'],kind='unavailable',ids=[],run=run['id'])
                r['actions'] = [missed]+r['actions'][:99]
            if not run['trial']:
                conn.execute('UPDATE reports SET tracking=0 WHERE id=?',(key,))
            _update(conn,r)


def on_verdict(ctx, run):
    if not run.get('report_id'):
        return
    with _session(ctx) as conn:
        r = _get(conn,ctx,run['report_id'])
        for check in r['checks']:
            if check['run']==run['id']:
                check['verdict'] = run['verdict']
                _update(conn,r)
                return
