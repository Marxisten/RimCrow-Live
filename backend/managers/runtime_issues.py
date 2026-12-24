"""Project verified log diagnoses onto the participating mods. No calls to the model or order writes."""
from collections import Counter
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re

from backend.ai.diagnosis_report import public_text
from backend.ai.log_graph import build_graph
from backend.ai.log_issue_cards import _pid
from backend.managers import trial_lab
from backend.utils.player_log import PLAYER_HEADER

_START = re.compile(r'(?:Initializing new game|Loading game from file .+?) with mods:\s*$')
_ENTRY = re.compile(r'\s*-\s+([^\s<>]{1,160})(?: \(incompatible version\))?\s*$', re.I)
_RESET = b'Resetting mods config and trying again'
_PLAYER = 'Player.log'
_REALTIME = 'RimCrow_Realtime.log'


def _stamp(path):
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns, stat.st_ino


@lru_cache(maxsize=24)
def _scan(path, stamp, realtime):
    """Keep only package IDs. Never combine separate sessions or a list after recovery."""
    digest = hashlib.sha256()
    found, current, reset, invalid = None, None, 0, False

    def finish():
        nonlocal found, current, invalid
        if current is not None:
            if (not current or current.count('ludeon.rimworld')!=1 or
                    (found is not None and current!=found)):
                invalid = True
            found, current = current, None

    with path.open('rb') as stream:
        for line, raw in enumerate(stream, 1):
            digest.update(raw)
            if reset or invalid:
                continue
            if _RESET in raw:
                finish()
                reset = line
                continue
            if current is None and b'with mods:' not in raw:
                continue
            if realtime:
                try:
                    message = json.loads(raw.decode('utf-8-sig')).get('message')
                except (UnicodeError, ValueError, AttributeError, RecursionError):
                    continue
                if not isinstance(message, str):
                    continue
                lines = message.splitlines()
            else:
                lines = [raw.decode('utf-8-sig', errors='replace')]
            for text in lines:
                if current is not None:
                    if match := _ENTRY.fullmatch(text):
                        current.append(match[1].lower())
                        if len(current)>8192:
                            invalid = True
                            break
                        continue
                    if text.lstrip().startswith('- '):
                        invalid = True
                    finish()
                if 'with mods:' in text and _START.fullmatch(PLAYER_HEADER.sub('',text)):
                    current = []
            if realtime:
                finish()
    finish()
    if stamp!=_stamp(path):
        raise ValueError('log changed')
    return dict(digest=digest.hexdigest(), ids=found, invalid=invalid, reset=reset, date=stamp[1]/1e9)


def _scan_file(item):
    path = Path(item['path'])
    if not path.is_file() or path.is_symlink():
        return None
    return _scan(path, _stamp(path), 'Realtime' in item['name'])


def launches(ctx):
    try:
        return trial_lab._load(ctx)['runs']
    except (OSError, KeyError, ValueError, TypeError):
        return []


def _unique(tokens):
    counts = Counter(_pid(token) for token in tokens)
    return {_pid(t):t for t in tokens if _pid(t) and counts[_pid(t)]==1}


def _match(runs, digest, family):
    if not re.fullmatch('[0-9a-f]{64}', digest):
        return []
    suffix = '-' + digest[:16] + '_' + family
    return [(run,name) for run in runs for name in run['logs'] if name.endswith(suffix)]


def _scope(run, trace, ids=None):
    """A printed list overrides the launch request, including when it contains fewer mods."""
    run, trace = run or {}, trace or {}
    observed = trace.get('ids')
    if trace.get('invalid') or (observed is None and not run):
        return None
    planned = _unique(run.get('ids', []))
    members = _unique(observed) if observed is not None else planned
    if ids is not None:
        members = {p:t for p,t in members.items() if p in ids}
    result = {}
    for pid, token in members.items():
        chosen = planned.get(pid,token)
        if token.endswith(('_steam','_local')) and token!=chosen:
            chosen = token
        result[pid] = dict(pid=pid, token=chosen, stamp=run.get('files',{}).get(chosen))
    return dict(run=run.get('id') or trace['digest'], date=run.get('date') or trace['date'],
                source='log' if observed is not None else 'snapshot', reset=trace.get('reset',0),
                members=result)


def _player(run, files):
    names = [n for n in run['logs'] if n.endswith('_'+_PLAYER)]
    if len(names)>1:
        return dict(invalid=True)
    if names and names[0] in files:
        item = _scan_file(files[names[0]])
        if not item or not names[0].endswith('-'+item['digest'][:16]+'_'+_PLAYER):
            return dict(invalid=True)
        return item
    return None


def _resolve(report, runs, files, trace=None):
    digest = report['log_sha256']
    family = _REALTIME if 'Realtime' in report['filename'] else _PLAYER
    matches = _match(runs,digest,family)
    if len(matches)>1:
        return None
    run, name = matches[0] if matches else (None, report['filename'])
    if trace is None and name in files:
        trace = _scan_file(files[name])
    if trace and trace['digest']!=digest:
        return None
    if family==_REALTIME and run and (not trace or trace['ids'] is None):
        player = _player(run, files)
        if player:
            # Line numbers in the companion stream and Player.log are independent.
            trace = dict(player, reset=(trace or {}).get('reset',0))
    ids = {m.get('package_id') for c in report['issues'] for m in c['mods']}
    return _scope(run,trace,ids)


def capture(ctx, reader, report, path):
    """Freeze only the implicated identities, so log rotation need not erase evidence."""
    if report['source'] not in ('assistant','agent'):
        return
    files = {f['name']:f for f in reader.get_log_files()}
    trace = _scan_file(dict(name=report['filename'],path=path))
    runs = launches(ctx)
    if launch := _resolve(report,runs,files,trace):
        report['launch'] = launch
    if (trace and trace['digest']==report['log_sha256'] and report['filename'] in (_PLAYER,_REALTIME)
            and runs and not runs[0].get('ended') and runs[0]['date']-1<=trace['date']):
        report['pending_launch'] = dict(run=runs[0]['id'],size=Path(path).stat().st_size)


def completed_launch(report,run,logs):
    """A game can append lines between an in-game audit and exit. Verify the entire old prefix."""
    pending = report.get('pending_launch') or {}
    if pending.get('run')!=run['id'] or report['filename'] not in (_PLAYER,_REALTIME):
        return None
    files = {f['name']:f for f in logs if f['name'] in run['logs']}
    candidates = [f for f in files.values() if f['original']==report['filename']]
    if len(candidates)!=1:
        return None
    item = candidates[0]
    path = Path(item['path'])
    left = pending['size']
    if path.is_symlink() or not 0<left<=path.stat().st_size:
        return None
    stamp = _stamp(path)
    hashed = hashlib.sha256()
    with path.open('rb') as stream:
        while left:
            chunk = stream.read(min(left,1024*1024))
            if not chunk:
                return None
            hashed.update(chunk)
            left -= len(chunk)
    if hashed.hexdigest()!=report['log_sha256']:
        return None
    trace = _scan_file(item)
    if not trace or _stamp(path)!=stamp or not item['name'].endswith('-'+trace['digest'][:16]+'_'+item['original']):
        return None
    launch = _resolve(dict(report,log_sha256=trace['digest']),[run],files,trace)
    if launch:
        launch['final_digest'] = trace['digest']
    return launch


def _latest(runs,files):
    latest = max(runs,key=lambda r:r['date'],default=None)
    # A live/external run needs a real printed list, not a time-based guess at its load order.
    for name in (_PLAYER,_REALTIME):
        if name not in files:
            continue
        path = Path(files[name]['path'])
        if latest and path.stat().st_mtime <= (latest.get('ended') or latest['date']):
            continue
        trace = _scan_file(files[name])
        if not trace:
            continue
        matched = _match(runs,trace['digest'],name)
        if not matched:
            return _scope(None,trace)
    if not latest or not latest['logs']:
        return None
    return _scope(latest,_player(latest,files))


def _branches(report, ignored):
    # Reuse the graph's per-issue scores. Never borrow the highest score on an unrelated edge.
    cards = report['issues']
    if not any(c.get('owner') or c.get('conflict_pairs') or c.get('basis')=='assessment' for c in cards):
        return
    graph = build_graph(cards,report['base'],ignored=ignored,unavailable='history',ai=True)
    by_line = {c['target_line']:c for c in cards}
    muted = {frozenset(map(_pid,pair)) for pair in ignored}
    for mod in graph['mods']:
        pid = mod['pid']
        for link in mod['links']:
            score = link['score'] or 0
            evidence = link['evidence']
            if evidence=='mention' or score<45 or (score<60 and evidence=='possible'):
                continue
            card = by_line[link['line']]
            if card.get('confidence') not in ('confirmed','suspected'):
                continue
            if card.get('cause')=='conflict':
                members = {m['package_id'] for m in card['mods'] if m.get('role')=='conflict'}
                for pair in card.get('conflict_pairs',[]):
                    group = frozenset(pair)
                    if (len(pair)==len(group)==2 and pid==min(group) and group<=members and group not in muted):
                        kind = 'conflict' if evidence=='rule' and card['confidence']=='confirmed' else 'related'
                        yield card, tuple(sorted(group)), score, kind
            elif card.get('owner')==pid or card.get('basis')=='assessment':
                yield card, (pid,), score, 'related' if evidence=='possible' else 'self'


def _status(report, line, members, origin, latest, runs):
    if not latest:
        return 'unverified'
    current = latest['members']
    if any(m['pid'] not in current for m in members):
        return 'absent'
    for m in members:
        other = current[m['pid']]
        if m['token']!=other['token'] or (m['stamp'] and other['stamp'] and m['stamp']!=other['stamp']):
            return 'changed'
    if latest['run']==origin['run']:
        return 'matching'
    previous, now = runs.get(origin['run']), runs.get(latest['run'])
    # "Not seen" requires an explicit comparison of the same load order and file versions.
    if (previous and now and previous['ids']==now['ids'] and previous.get('files')==now.get('files')
            and all(m['stamp'] for m in members) and now['date']>previous['date']):
        for check in report.get('checks',[]):
            if check['run']!=now['id']:
                continue
            outcome = check['outcomes'].get(str(line),{}).get('status')
            if outcome=='gone' and check['verdict']=='passed':
                return 'clear'
            if outcome=='persistent':
                return 'matching'
    return 'review'


def collect(reports, runs, log_files, ignored=()):
    """Deduplicate repeated analyses by symptom and actual edge, ordered by launch, not chat time."""
    files = {item['name']:item for item in log_files}
    lookup = {run['id']:run for run in runs}
    latest, checked = None, False
    rows, unverified = {}, 0
    for report in reports:
        try:
            branches = list(_branches(report,ignored))
            if not branches:
                continue
            origin = report.get('launch') or _resolve(report,runs,files)
            if not origin:
                unverified += 1
                continue
            if not checked:
                checked = True
                try:
                    latest = _latest(runs,files)
                except (OSError,ValueError,KeyError):
                    latest = None
            for card, pids, score, kind in branches:
                line = card['target_line']
                if origin.get('reset') and (not line or line>=origin['reset']):
                    continue
                if not all(pid in origin['members'] for pid in pids):
                    continue
                names = {m['package_id']:m['name'] for m in card['mods'] if m.get('package_id')}
                members = [dict(origin['members'][pid],name=names[pid]) for pid in pids]
                status = _status(report,line,members,origin,latest,lookup)
                key = (pids,card.get('key') or card.get('ref') or card.get('evidence') or line)
                order = (origin['date'],report['created'],-line)
                if key in rows and order<=rows[key][0]:
                    continue
                rows[key] = (order,dict(report=report['id'],line=line,score=score,kind=kind,status=status,
                    members=members,source=origin['source'],date=origin['date'],repeats=card.get('repeat_count',1),
                    title=public_text(card['title'],100),evidence=public_text(card.get('evidence'),220)))
        except (OSError, KeyError, ValueError, TypeError, AttributeError):
            # One older, incomplete record cannot hide other verified results.
            unverified += 1
    result = sorted((v[1] for v in rows.values()),key=lambda r:(-r['score'],-r['date'],r['line']))
    return dict(rows=result,unverified=unverified)
