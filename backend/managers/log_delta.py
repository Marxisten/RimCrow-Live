"""Compare immutable runs locally. Work one physical record at a time, including Waylith logs."""
from collections import Counter, deque
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import threading

from backend.utils.player_log import PLAYER_HEADER, PLAYER_LEVELS, useful_frames
from backend.ai.player_incident import TYPE_FAILURE, EXCEPTION_LINE

_REFERENCE = re.compile(r'\[Ref\s+([a-f0-9]{6,20})\]', re.I)
_PLAIN_ERROR = re.compile(r'\b(?:error|exception|crash|failed|failure)\b|Exception:|Could not (?:resolve|load|find)|not defined in any loaded mods', re.I)
_WARNING = re.compile(r'\bwarn(?:ing)?\b|null texture passed to GUI', re.I)
_NORMALIZE = re.compile(r'0x[0-9a-f]+|\[Ref [a-f0-9]+\]|\b(?:line|token|id)\s*[:#]?\s*\d+\b|\s+', re.I)
_CLASS = re.compile(r'([\w.]+Exception)\b')
_LOCK = threading.Lock()


def _kind(msg):
    exc = _CLASS.search(msg)
    if exc:
        return exc.group(1).rsplit('.', 1)[-1]
    for word, label in (('texture', 'Texture'), ('matfrom', 'Texture'), ('xml', 'XML'),
                        ('could not load reference', 'Def'), ('could not resolve', 'Def'),
                        ('assembly', 'DLL'), ('patch', 'Patch')):
        if word in msg.lower():
            return label
    return 'Other'


def _key(level, phase, message, details):
    kind = _kind(message)
    frame = ' → '.join(list(useful_frames(details[:12000]))[:3])
    msg = _NORMALIZE.sub(' ', message[:350]).strip().lower()
    # Keep actual Def names and texture paths. A generic exception at two sites must remain distinct.
    return hashlib.sha256(repr((level, phase, kind, frame, msg)).encode()).hexdigest()[:24], kind, frame


def _records(path):
    current = None
    phase = 'startup'
    realtime = 'Realtime' in Path(path).name
    with open(path, encoding='utf-8-sig', errors='replace') as f:
        for n, raw in enumerate(f, 1):
            line = raw.rstrip('\r\n')
            if not line:
                continue
            if realtime:
                try:
                    data = json.loads(line)
                    if not isinstance(data, dict):
                        continue
                    level = str(data.get('level', '')).upper()
                    level = PLAYER_LEVELS.get(level, level)
                    if level in ('ERROR', 'WARNING'):
                        ctx = data.get('context') or {}
                        yield n, level, str(ctx.get('phase') or 'unknown'), str(data.get('message', '')), \
                            str(data.get('details', '')), max(1, int(data.get('count') or 1))
                except (ValueError, TypeError, AttributeError):
                    continue
                continue
            header = PLAYER_HEADER.match(line)
            if not header and current and (line.startswith((' ', '\t', 'at ', '[Ref ', '(Filename:', 'Duplicate stacktrace'))
                                           or EXCEPTION_LINE.match(line)
                                           or (TYPE_FAILURE in current[3] and line.startswith((
                                               'Could not load type ', 'Could not load file or assembly ')))):
                if len(current[4]) < 24000:
                    current[4] += line[:4096] + '\n'
                continue
            if current:
                yield current
                current = None
            if header:
                level = PLAYER_LEVELS.get(header['level'], header['level'])
                line = line[header.end():]
            else:
                level = 'ERROR' if _PLAIN_ERROR.search(line) else 'WARNING' if _WARNING.search(line) else 'INFO'
            if line.startswith(('Loading game from file', 'Initializing new game', 'Started new game', 'Root level exception in Update')):
                phase = 'runtime'
            if line.startswith(('Log file contents:', 'RimWorld ', 'Loading mods')):
                phase = 'startup'
            if level in ('ERROR', 'WARNING'):
                current = [n, level, phase, line[:2048], '', 1]
        if current:
            yield current


@lru_cache(maxsize=6)
def _summary(path, mtime_ns, size):
    groups, refs = {}, {}
    counts = Counter()
    for line, level, phase, message, details, count in _records(path):
        match = _REFERENCE.search(message + '\n' + details[:900])
        ref = match[1].upper() if match else ''
        identity = (level, phase, ref, _NORMALIZE.sub(' ', message[:350]).strip().lower())
        key = refs.get(identity) if ref else None
        if not key:
            key, kind, frame = _key(level, phase, message, details)
            if ref:
                key += ':' + ref
                refs[identity] = key
            if key not in groups:
                groups[key] = dict(line=line, level=level, phase=phase, kind=kind, frame=frame[:180],
                                   message=message[:300], ref=ref, refs=[], count=0)
            if ref:
                groups[key]['refs'].append(ref)
        groups[key]['count'] += count
        counts[level] += count
    stat = os.stat(path)
    if (stat.st_mtime_ns, stat.st_size) != (mtime_ns, size):
        raise ValueError('日志已变化，请刷新后重试')
    return groups, dict(counts)


def summarize(path):
    stat = os.stat(path)
    with _LOCK:
        return _summary(str(path), stat.st_mtime_ns, stat.st_size)


def compare(old, new, mode='', search='', page=1):
    before, totals_a = summarize(old)
    after, totals_b = summarize(new)
    results, counts, types = [], Counter(), {}
    for key in after.keys() | before.keys():
        a, b = before.get(key, {}).get('count', 0), after.get(key, {}).get('count', 0)
        status = 'new' if not a else 'gone' if not b else 'persistent'
        row = after.get(key) or before[key]
        counts[status] += 1
        stats = types.setdefault(row['kind'], [0, 0])
        stats[0] += a
        stats[1] += b
        if mode and status != mode:
            continue
        if search and search.upper() not in row['refs'] and search.lower() not in ' '.join(row[k] for k in ('kind','level','message','ref','frame','phase')).lower():
            continue
        results.append(dict(row, refs=row['refs'][:10], key=key, status=status, old=a, new=b))
    results.sort(key=lambda r: (r['level'] != 'ERROR', r['status']!='new', r['status']=='gone',
                                -abs(r['new']-r['old']), r['line'], r['key']))
    offset = max(0, int(page)-1)*80
    return dict(total=len(results), counts=dict(counts), types=types, previous=totals_a, current=totals_b,
                rows=results[offset:offset+80])


def context_lines(manager, name, number, reference='', *, exact=False):
    path = manager.resolve_log_file_path(name)
    if not path or int(number) < 1:
        raise ValueError('日志不可用')
    ref = str(reference or '').strip().upper()
    if ref and not re.fullmatch('[A-F0-9]{6,20}', ref):
        raise ValueError('无效的日志引用')
    # A repeat can have just the Ref. Prefer its first stack in this same file.
    target = int(number)
    if ref:
        with open(path, encoding='utf-8-sig', errors='replace') as f:
            for n, line in enumerate(f,1):
                if exact and n < target:
                    continue
                if exact and n > target+60:
                    raise ValueError('未找到对应行的日志引用')
                if '[REF '+ref+']' in line.upper():
                    target = n
                    break
            else:
                raise ValueError('该引用已不在此文件中，请选择对应的历史日志')
    before = deque(maxlen=6)
    context = []
    realtime = 'Realtime' in Path(path).name
    truncated = False
    with open(path, encoding='utf-8-sig', errors='replace') as f:
        end = target+5
        for i, raw in enumerate(f,1):
            if i < target-6:
                continue
            text = raw.rstrip('\r\n')
            if realtime:
                try:
                    data = json.loads(text)
                    text = str(data['message'])+'\n'+str(data.get('details',''))
                except (ValueError, TypeError, KeyError):
                    pass
            if i < target:
                before.append([i,text[:1500]])
                continue
            if i == target:
                context.extend(before)
            if i > end:
                break
            if i >= target+240:
                truncated = True
                break
            if not realtime and i>target and text.startswith((' ', '\t','at ','[Ref ', '(Filename:')):
                end = i+4
            limit = 20000 if i==target else 2500
            if len(text)>limit:
                truncated = True
            context.append([i,text[:limit]])
    if not context:
        raise ValueError('该行已不在日志中')
    return dict(lines=context, line=target, truncated=truncated)
