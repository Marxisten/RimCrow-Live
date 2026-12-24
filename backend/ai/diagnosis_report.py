"""Portable, data-only reports. A suggestion is a hint about an existing local log line."""
from collections import defaultdict
import json
import re

from backend.ai.log_issue_cards import _card, _pid, _text

FORMAT = 'rimcrow.diagnosis.v1'
MAX_DOCUMENT = 2 * 1024 * 1024
MAX_ISSUES = 200
MISSING_TYPE = re.compile(r"\bCould not find (?:a )?type named ['\"]?([\w.+]+)", re.I)
_PROTECTED = ('rmm.companion', 'rimcrow.companion', 'brrainz.harmony')
_PRIVATE = re.compile(r'(?i)(?:[a-z]:[\\/]|\\\\|/(?:home|Users)/)[^\r\n,;"]+|'
                      r'(?:authorization|cookie|api[_ -]?key|access[_ -]?token)\s*[:=][^\r\n]+|https?://\S+')


class ReportError(ValueError):
    """A non-sensitive validation message suitable for the UI."""


def parse_document(raw):
    if not isinstance(raw, str) or len(raw.encode('utf8', errors='replace')) > MAX_DOCUMENT:
        raise ReportError('报告超过 2 MB，请拆分后再导入。')
    try:
        doc = json.loads(raw.lstrip('\ufeff'))
    except (ValueError, RecursionError):
        raise ReportError('无法读取 JSON 报告，请检查文件格式。') from None
    if not isinstance(doc, dict) or doc.get('format') != FORMAT:
        raise ReportError('请导入 rimcrow.diagnosis.v1 格式的报告。')
    if not isinstance(doc.get('filename'), str) or not doc['filename'] or len(doc['filename']) > 180:
        raise ReportError('报告缺少对应的游戏日志文件名。')
    digest = doc.get('log_sha256')
    if digest is not None and (not isinstance(digest, str) or not re.fullmatch('[a-f0-9]{64}', digest)):
        raise ReportError('日志摘要无效。')
    validate_hints(doc.get('issues'))
    return doc


def validate_hints(items):
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_ISSUES:
        raise ReportError('每份报告应包含 1 至 200 个问题。')
    seen = set()
    for item in items:
        line = item.get('target_line') if isinstance(item, dict) else None
        external = (line==0 and item.get('event')=='fatal_exit'
                    and re.fullmatch('[a-f0-9]{64}',str(item.get('log_sha256',''))))
        if type(line) is not int or not (external or 0 < line <= 2**31) or line in seen:
            raise ReportError('报告中的日志行号无效或重复。')
        seen.add(line)
        mods = item.get('mods', [])
        moves = item.get('moves', [])
        if (not isinstance(mods, list) or len(mods) > 24 or not all(isinstance(m, dict) for m in mods)
                or not isinstance(moves, list) or len(moves) > 24 or not all(isinstance(m, dict) for m in moves)
                or any(not isinstance(item.get(k, ''), str) for k in ('evidence','title','ref','reason','cause'))
                or (item.get('ref') and not re.fullmatch('[a-fA-F0-9]{6,20}', item['ref']))):
            raise ReportError(f'第 {line} 行的证据、引用或 Mod 信息格式有误。')


def verify_hints(rows, hints, digest_verified=False):
    by_line = {r['target_line']:r for r in rows}
    for hint in hints:
        line = hint['target_line']
        row = by_line.get(line)
        ref = hint.get('ref','').upper()
        evidence = _text(hint.get('evidence'), 500)
        if (not row or (line==0 and (row.get('event')!='fatal_exit'
                     or hint.get('log_sha256')!=(row.get('crash') or {}).get('log_sha256')))
                or not (digest_verified or ref or evidence)
                or (ref and ref != row.get('ref','').upper())
                or (evidence and evidence not in _text(row.get('message_preview'), 600)
                    and evidence not in public_text(row.get('message_preview'), 600))):
            raise ReportError(f'第 {line} 行与本地日志不符，请核对文件、原文或 Ref。')


def public_text(value, limit=600):
    return _text(_PRIVATE.sub('[已隐藏]', str(value or '')), limit)


def _proposal(row, hint, positions):
    # Never use positions from an imported document. Check the live saved order as well.
    card = _card(row, hint)
    ids = {m['package_id'] for m in card['mods']}
    current = ids & positions.keys()
    conflicts = [m for m in card['mods'] if m['role']=='conflict']
    pairs = [p for p in row.get('conflict_pairs', []) if len(p)==2 and set(p)<=current]
    if conflicts and not all(m['package_id'] in current for m in conflicts):
        participants = {pid for pair in pairs for pid in pair}
        for mod in conflicts:
            if mod['package_id'] not in participants:
                mod['role'] = 'related'
        conflicts = [m for m in conflicts if m['role']=='conflict']
        if not conflicts:
            card.update(cause='unknown', reason='相关项未同时出现在已保存清单中，无法确认当前冲突。')
    historical_order = card['cause']=='order'
    if historical_order:
        card['moves'] = [e for e in card['moves'] if {e['package_id'], e['after']} <= current
                         and positions[e['package_id']] < positions[e['after']]]
        if not card['moves']:
            history = card['reason'].split('。')[0] if row.get('assemblies') or row.get('def_evidence') else ''
            note = history+'。' if history else ''
            card.update(cause='unknown', reason=note+'当前清单没有这项倒置，请保留现有顺序并复测。')
            for mod in card['mods']:
                if mod['role']=='suspect':
                    mod['role']='related'
    info = row.get('assemblies') or {}
    owner = info.get('owner')
    if info:
        card['title'] = _text(hint.get('title'), 90) or f"{info['consumer']} · {card['title']}"
        card['assembly'] = dict(consumer=info['consumer'], dependencies=info['dependencies'],
                                examples=info.get('examples',[]), type_count=info['type_count'])
    candidates = [m['package_id'] for m in card['mods'] if m['role']=='suspect']
    if row.get('event')=='fatal_exit':
        origin=row.get('crash_owner')
        candidates=[origin] if origin in ids else []
        confidence,basis=('suspected','native_crash') if candidates else ('related' if ids else 'unknown','trace')
        if candidates:
            card['owner']=origin
    elif row.get('recipe'):
        info=row['recipe']
        origin, provider = info['owner']['package_id'], info['provider']['package_id']
        card['recipe']=info
        confidence,basis='related','trace'
        candidates=[]
        if {origin,provider}<=ids and origin in current and provider not in current:
            confidence,basis='suspected','recipe'
            card['owner']=origin
            candidates=[origin]
        elif provider in current:
            card['reason']='启动时缺少的配方来源现已启用，请保留当前顺序并重新验证。'
    elif card['cause']=='conflict':
        confirmed = row.get('conflict_basis') != 'message'
        # Preserve the actual edges. A mentioning B and C does not imply B conflicts with C.
        card['conflict_pairs'] = pairs
        # Test one side only. Prefer the later entry, without blaming it for the failure.
        candidates = [max((m['package_id'] for m in conflicts), key=positions.get)]
        confidence = 'confirmed' if confirmed else 'suspected'
        basis = 'incompatibility' if confirmed else 'message'
    elif card['cause']=='order':
        candidates = []
        confidence, basis = 'confirmed','order'
    elif historical_order:
        candidates = []
        confidence, basis = 'related', 'corrected'
    elif owner and owner in ids:
        confidence, basis = 'suspected','assembly'
        card['owner'] = owner
        candidates = [owner]
        for mod in card['mods']:
            if mod['package_id']==owner:
                mod['role'] = 'suspect'
    elif row.get('initialization_owner') in ids:
        confidence,basis='suspected','initialization'
        card['owner']=row['initialization_owner']
        candidates=[card['owner']]
    elif candidates:
        confidence = 'suspected'
        basis = 'definition' if row.get('def_evidence') else 'assessment'
        card['explicit_mods'] = [*row.get('explicit_mods',[])]
        if row.get('failing_method_owner'):
            card['explicit_mods'].append(row['failing_method_owner'])
        if basis == 'definition':
            card['owner'] = _pid((row['def_evidence'].get('definition') or {}).get('package_id'))
        else:
            candidates=[p for p in candidates if p in card['explicit_mods']]
            for mod in card['mods']:
                if mod['role']=='suspect' and mod['package_id'] not in candidates:
                    mod['role']='related'
            if not candidates:
                confidence,basis='related','trace'
    elif ids:
        confidence, basis = 'related','trace'
    else:
        confidence, basis = 'unknown','unknown'
    # Keep an unverified mention visible, but with no navigable or mutable identity.
    unknown = set()
    for mod in hint.get('mods', []):
        pid = _pid(mod.get('package_id'))
        name = _text(mod.get('name'),120) or pid
        if not pid and sum(m['name'].casefold()==name.casefold() for m in card['mods'])==1:
            continue
        if name and pid not in ids and name not in unknown:
            unknown.add(name)
            card['mods'].append(dict(name=name, package_id='', unresolved=True, role='related'))
    if hint.get('_verified_line'):
        card['cited_line'] = hint['_verified_line']
        card['cited_text'] = hint['_verified_text']
    assessment = _text(hint.get('reason'),500)
    if assessment and assessment != card['reason']:
        card['assessment'] = assessment
    card.update(confidence=confidence, basis=basis,
                trial=[p for p in candidates if p in current and p not in _PROTECTED
                       and not p.startswith('ludeon.rimworld')],
                evidence=_text(row.get('message_preview'),600),
                stack=str(row.get('stack_preview') or '')[:1200],
                event=row.get('event',''), children=[], child_count=0, child_repeats=0)
    if row.get('symptom'):
        card['symptom']=row['symptom']
    return card


def root_lines(rows):
    """Collapse only a matching *unique* failed consumer namespace, and only downstream."""
    owners = defaultdict(set)
    by_reset = {}
    parents = {}
    for row in sorted(rows, key=lambda r:r['target_line']):
        line = row['target_line']
        if row.get('assemblies'):
            info = row['assemblies']
            owners[info['consumer'].lower()].add(line)
            # A DLL often uses types defined by another assembly (ClassesAndJobs → ARimReborn).
            # This is a potential cascade, never a confirmed cause or a new trial candidate.
            for example in info.get('examples',[]):
                namespace = example.rpartition('.')[0].lower()
                if namespace and namespace.split('.')[0] not in ('verse','rimworld','system','unityengine','harmonylib'):
                    owners[namespace].add(line)
        if row.get('event') == 'mods_reset':
            by_reset['line'] = line
        elif (row.get('event')=='recovery_failed' or
              (row.get('event')=='after_reset' and not row.get('matched_mods'))) and by_reset:
            parents[line] = by_reset['line']
        elif match := MISSING_TYPE.search(row.get('message_preview','')):
            symbol = match[1].lower()
            parts = symbol.split('.')
            sources = {n for i in range(1,min(len(parts),16)) for n in owners.get('.'.join(parts[:i]), ())}
            if len(sources)==1:
                parents[line] = next(iter(sources))
    return parents


def make_cards(rows, hints, base):
    positions = {_pid(t): i for i,t in enumerate(base)}
    lookup = {h['target_line']: h for h in hints}
    parents = root_lines(rows)
    cards = {r['target_line']: _proposal(r, lookup.get(r['target_line'], {}), positions)
             for r in rows if r['target_line'] not in parents}
    for line,card in cards.items():
        related = lookup.get(line,{}).get('related_lines')
        if isinstance(related,list):
            card['related_lines'] = sorted({n for n in related[:8] if type(n) is int and n>line and n in cards
                                             and card['event']!='fatal_exit'})
    # The same unowned namespace can generate hundreds of distinct missing classes.
    # Group its plain messages only. Keep named owners, selected rows, mixed severity,
    # references and explicit graph edges separate; grouping is not evidence of causation.
    independent = {r['target_line'] for r in rows if r.get('selected')} | set(parents.values())
    for line,card in cards.items():
        if card.get('related_lines'):
            independent.update([line,*card['related_lines']])
    namespaces = {}
    for line,card in sorted(cards.items()):
        if (line in independent or card['mods'] or card['event'] or card['ref']
                or card['cause']!='unknown' or not (match:=MISSING_TYPE.match(card['evidence']))):
            continue
        namespace = match[1].rpartition('.')[0]
        if not namespace or namespace.split('.')[0].lower() in ('verse','rimworld','system','unityengine','harmonylib'):
            continue
        first = namespaces.setdefault((namespace,card['level']),line)
        if first!=line:
            parents[line]=first
            cards[first]['title']=f'缺少同一系列的类型 · {namespace}'
            del cards[line]
    for row in rows:
        line=row['target_line']
        if line not in cards:
            continue
        if row.get('recovery_failed_line'):
            cards[line]['recovery_failed_line']=row['recovery_failed_line']
        if row.get('recipe'):
            target=row['recipe']['reset_line']
            if target in cards and target>line:
                cards[line]['related_lines']=[target]
        if row.get('reset_line') in cards and row['reset_line']<line:
            parent=cards[row['reset_line']]
            parent['related_lines']=sorted(set(parent.get('related_lines',[])) | {line})
    for row in sorted(rows, key=lambda r:r['target_line']):
        line = row['target_line']
        if line not in parents:
            continue
        parent = cards[parents[line]]
        parent['child_count'] += 1
        parent['child_repeats'] += row.get('repeat_count',1)
        if len(parent['children']) < 200:
            parent['children'].append(dict(target_line=line, ref=row.get('ref',''), level=row['level'],event=row.get('event',''),
                symptom=row.get('symptom',''),
                repeat_count=row.get('repeat_count',1), evidence=_text(row['message_preview'],350),
                stack=str(row.get('stack_preview') or '')[:300],
                title=_text(lookup.get(line,{}).get('title'),90)))
    def priority(item):
        # Do not bury the event that reset the session below thousands of later draw errors.
        if item['event']=='fatal_exit':
            rank = -3
        elif item['event']=='recipe_parent':
            rank = -2
        elif item['event']=='mods_reset' and item.get('recovery_failed_line'):
            rank = -1
        elif item.get('assembly'):
            rank = 0
        elif item['event'] in ('mods_reset','building_candidate','blueprint_error'):
            rank = 1
        else:
            rank = 2
        return (rank,item['level']!='ERROR',
                ('confirmed','suspected','related','unknown').index(item['confidence']),
                -item['repeat_count'], item['target_line'])
    return sorted(cards.values(), key=priority)


def portable(report):
    positions = {_pid(t):i for i,t in enumerate(report['base'],1)}
    fields = ('target_line','ref','level','title','reason','cause','mods','moves','repeat_count','confidence')
    items = []
    for card in report['issues']:
        item = {k:card[k] for k in fields}
        if card.get('event')=='fatal_exit':
            item.update(event='fatal_exit',log_sha256=report['log_sha256'],location=card['location'])
        item['mods'] = [dict(m, saved_position=positions.get(m['package_id'])) for m in card['mods']]
        item.update(evidence=public_text(card['evidence']), stack=public_text(card['stack']),
                    title=public_text(card['title']), reason=public_text(card['reason']),
                    followups=[dict(target_line=r['target_line'], ref=r['ref'], evidence=public_text(r['evidence']))
                               for r in card['children']])
        if card.get('assembly'):
            item['assembly'] = card['assembly']
        if card.get('assessment'):
            item['reason'] = public_text(card['assessment'])
        items.append(item)
    result = dict(format=FORMAT, filename=report['filename'], profile=report['profile'],
                  log_sha256=report['log_sha256'], issues=items)
    if len(json.dumps(result,ensure_ascii=False).encode('utf8')) > MAX_DOCUMENT:
        for item in items:
            item.pop('followups',None)
    if len(json.dumps(result,ensure_ascii=False).encode('utf8')) > MAX_DOCUMENT:
        raise ReportError('导出内容超过 2 MB，请缩小分析范围。')
    return result
