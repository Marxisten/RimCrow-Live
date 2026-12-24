"""Evidence and minimum trial coverage for one verified game log. No game state writes."""
from collections import Counter, defaultdict
import re

from backend.ai.diagnosis_report import _PROTECTED
from backend.ai.log_issue_cards import _pid, _text

# Only local observations can set the impact tier. A model explanation is never proof of a crash.
_IMPACT = (
    (100, 'load', re.compile(
        r'\b(?:cannot|could not|failed to|unable to) (?:start|launch|initialize|load|generate|create) '
        r'(?:a |the )?(?:game|rimworld|save(?:game)?|map|world)\b|'
        r'\b(?:exception|error|failure|failed) (?:while |when |during )?(?:starting|launching|loading|generating|creating) '
        r'(?:a |the )?(?:game|save(?:game)?|map|world)\b|'
        r'\b(?:map|world|savegame|game) (?:loading|generation|startup) failed\b|'
        r'\b(?:fatal error in gc|outofmemoryexception|crash!!!|game (?:crashed|froze)|main thread deadlock)|'
        r'(?:地图|存档|游戏|世界)(?:无法(?:生成|启动|加载|读取|进入)|(?:生成|加载|读取|启动)失败|卡死|崩溃)|'
        r'无法(?:启动游戏|进入游戏|生成地图|加载(?:地图|存档))|读档失败', re.I)),
    (80, 'play', re.compile(
        r'exception (?:while )?(?:ticking|executing (?:job|toil)|saving|starting job)|'
        r'\b(?:jobdriver|pathfinder|tickmanager)\b.{0,40}(?:exception|failed)|'
        r'failed to (?:save game|start job)|severe (?:lag|stall)|严重卡顿|无法存档|任务执行失败', re.I)),
    (10, 'visual', re.compile(
        r'null texture passed to gui\.drawtexture|could not load (?:unityengine\.)?texture|'
        r'failed to (?:find|load) (?:any )?(?:textures?|icon)|missing (?:icon|texture)|'
        r'\b(?:icon|texture) (?:not found|missing)|(?:图标|贴图)缺失', re.I)),
    (50, 'feature', re.compile(
        r'(?:exception|error) (?:in |while )?(?:window|ongui|drawing|rendering|opening)|'
        r'(?:exception|error) filling window|reflectiontypeloadexception|could not find (?:a )?type named|'
        r'could not load type |could not load file or assembly|failed to initialize (?:mod|component)|'
        r'error while instantiating a mod of type|could not execute post-long-event action|'
        r'\bfailed to patch |has (?:no|null) thingclass|exception loading def from file|'
        r'未能初始化模组|界面无法打开|菜单无法使用', re.I)),
)


def classify_impact(row):
    event = row.get('event')
    if event=='fatal_exit':
        return 100, 'fatal_exit'
    if event=='recovery_failed' or row.get('recovery_failed_line') or (event=='mods_reset' and any(
            'Could not recover from errors loading play data' in c.get('evidence','') for c in row.get('children',()))):
        return 100, 'recovery_failed'
    if event=='recipe_parent':
        return 50, 'recipe'
    if event=='patch_failure':
        return 50, 'feature'
    if event=='mods_reset':
        return 100, 'startup'
    text = str(row.get('evidence') or row.get('message_preview') or '')[:600]
    for value, label, pattern in _IMPACT:
        if pattern.search(text):
            if label=='load':
                subject=pattern.search(text)[0].lower()
                if 'map' in subject or '地图' in subject or '世界' in subject or 'world' in subject.replace('rimworld',''):
                    label='map'
                elif 'save' in subject or '存档' in subject or '读档' in subject:
                    label='save'
                elif re.search('crash|froze|deadlock|崩溃|卡死',subject):
                    label='crash'
            return value, label
    if row.get('assembly') or event in ('assembly_types','blueprint_error','building_candidate'):
        return 50, 'feature'
    if row.get('cause') in ('conflict','order') and row.get('level') == 'ERROR':
        return 50, 'rules'
    return None, 'unknown'


def minimum_cover(groups, order, budget=40000):
    """Cover all actionable branches. Exact for small components, bounded for very large ones.

    Each clause requires at least one candidate. Count has priority over tie-breaks.
    A shared candidate is evaluated once regardless of message count.
    """
    rank = {p:i for i,p in enumerate(order)}
    clauses = sorted({frozenset(g) for g in groups if g},
                     key=lambda g:(len(g),sorted(rank[p] for p in g)))
    # Singletons force a choice. Supersets impose no additional constraints.
    forced = {next(iter(g)) for g in clauses if len(g)==1}
    remaining = [g for g in clauses if g.isdisjoint(forced)]
    incidence = defaultdict(set)
    for i, group in enumerate(remaining):
        for p in group:
            incidence[p].add(i)
    chosen = set(forced)
    exact = True
    unseen = set(range(len(remaining)))
    while unseen:
        pending = [min(unseen)]
        component, candidates = set(), set()
        while pending:
            i = pending.pop()
            if i not in unseen:
                continue
            unseen.remove(i)
            component.add(i)
            for p in remaining[i] - candidates:
                candidates.add(p)
                pending.extend(incidence[p] & unseen)
        ordered = sorted(candidates, key=rank.get)
        indexes = sorted(component)
        bits = {i:1 << j for j,i in enumerate(indexes)}
        masks = {p:sum(bits[i] for i in incidence[p]) for p in ordered}
        initial = mask = (1 << len(indexes)) - 1
        greedy = []
        while mask:
            best = max(ordered, key=lambda p:(masks[p] & mask).bit_count())
            greedy.append(best)
            mask &= ~masks[best]
        # Remove choices made redundant by a later pick.
        for p in reversed(greedy.copy()):
            if all((remaining[i] & set(greedy)) - {p} for i in incidence[p]):
                greedy.remove(p)
        best = tuple(sorted(greedy, key=rank.get))
        if len(ordered)>30 or len(indexes)>100 or budget<=0:
            exact = False
        else:
            def cost(values):
                return len(values), tuple(rank[v] for v in values)

            def solve(todo, picked):
                nonlocal budget, best, exact
                if not todo:
                    option = tuple(sorted(picked, key=rank.get))
                    if cost(option)<cost(best):
                        best = option
                    return
                if len(picked)>=len(best):
                    return
                if budget <= 0:
                    exact = False
                    return
                budget -= 1
                maximum = max((v & todo).bit_count() for v in masks.values())
                if len(picked)+(todo.bit_count()+maximum-1)//maximum>len(best):
                    return
                i = indexes[(todo & -todo).bit_length()-1]
                for p in sorted(remaining[i],key=rank.get):
                    solve(todo & ~masks[p],picked+(p,))
            solve(initial,())
        chosen.update(best)
    return [p for p in order if p in chosen], exact


def _event(row):
    impact, label = classify_impact(row)
    return dict(line=row['target_line'], title=row.get('title') or _text(row.get('evidence'),90),
                **{k:row[k] for k in ('location','crash_time','event','recovery_failed_line','symptom') if row.get(k)},
                **({'stack':row['stack']} if row.get('event') and row.get('stack') else {}),
                evidence=_text(row.get('evidence'),450), ref=row.get('ref',''),
                level='WARNING' if row.get('level') in ('WARNING','WARN') else 'ERROR',
                count=row.get('repeat_count',1), impact=impact, effect=label)


def _branch(card, members, ignored):
    """Return evidence-backed alternatives per independent relationship, never a clique."""
    if card.get('event') in ('after_reset','recovery_exception','recovery_failed','mods_reset'):
        return [], 'recovery'
    if card.get('cause')=='order' or card.get('basis') in ('order','corrected'):
        return [], 'order'
    if card.get('cause')=='conflict':
        pairs = card.get('conflict_pairs') or []
        valid = [frozenset(p) for p in pairs if len(set(p))==2 and set(p)<=members]
        if not valid:
            return [], 'unknown'
        return [pair for pair in valid if pair not in ignored], 'ignored'
    if card.get('basis') in ('assembly','definition','initialization','native_crash','recipe') and card.get('owner') in members:
        return [{card['owner']}], ''
    if card.get('basis')=='assessment':
        verified = set(card.get('explicit_mods',())) & set(card.get('trial',())) & members
        if verified:
            return [verified], ''
    return [], 'reference' if members else 'unknown'


def build_graph(cards, base, *, blocked=None, ignored=(), unavailable='', ai=False):
    counts = Counter(map(_pid,base))
    active = {_pid(t):t for t in base if counts[_pid(t)]==1}
    ignored = {frozenset(map(_pid,pair)) for pair in ignored if len(pair)==2}
    mods, issues, jobs, excluded = {}, [], [], []
    lines = {c['target_line'] for c in cards}
    by_line = {c['target_line']:c for c in cards}
    for card in cards:
        problem = _event(card)
        line = problem['line']
        children = [_event(r) for r in card.get('children', [])]
        problem.update(reason=card.get('reason',''), cause=card.get('cause','unknown'),
                       basis=card.get('basis','unknown'), children=children,
                       child_count=card.get('child_count',len(children)),
                       child_repeats=card.get('child_repeats',0),
                       related=[n for n in card.get('related_lines',[]) if n in lines and n>line])
        issues.append(problem)
        members = {m['package_id'] for m in card['mods'] if m.get('package_id')}
        groups, reason = _branch(card,members,ignored)
        subjects = set().union(*groups)
        if not groups:
            excluded.append(dict(line=line,reason=reason))
        else:
            jobs.extend((line,g) for g in groups)
        for entry in card['mods']:
            p = entry.get('package_id')
            if not p:
                continue
            stop = (unavailable or ('duplicate' if counts[p]>1 else 'inactive' if p not in active
                    else 'protected' if p in _PROTECTED or p.startswith('ludeon.rimworld')
                    else (blocked or {}).get(p,'')))
            mod = mods.setdefault(p,dict(pid=p,token=active.get(p,''),name=entry.get('name') or p,
                score=None,lines=[],links=[],level='WARNING',blocked=stop,advice='',why='',selected=False))
            direct = p in subjects
            indirect = direct and card.get('basis') in ('message','assessment','recipe')
            weight = 60 if indirect else 90 if direct else 20
            # Children are possible cascades. Never propagate an unrelated post-reset event.
            paths = [(problem,weight)]
            if direct and card.get('basis')=='recipe':
                reset=by_line.get(card['recipe']['reset_line'])
                if reset and reset.get('event')=='mods_reset':
                    paths.append((_event(reset),60))
            if direct and card.get('basis')=='assembly':
                paths.extend((child,60) for child in children)
            event, factor = max(paths,key=lambda path:(path[0]['impact'] or 0)*path[1])
            score = round(event['impact']*factor/100) if event['impact'] else None
            advice = entry.get('recommendation') if ai else ''
            if advice not in ('keep','pause','check') or not entry.get('why'):
                advice = ''
            if advice=='pause' and not direct:
                # Don't display a model's unsupported instruction as an explanation of "check".
                advice = ''
            why = _text(entry.get('why'),150) if advice else ''
            link = dict(line=line,role=entry.get('role','related'),weight=factor,score=score,
                        via=event['line'],impact=event['impact'],advice=advice,why=why,
                        evidence='rule' if direct and card.get('basis')=='incompatibility' else
                                 'direct' if direct and not indirect else 'possible' if direct else 'mention')
            mod['lines'].append(line)
            mod['links'].append(link)
            if problem['level']=='ERROR':
                mod['level']='ERROR'
            if 'line' not in mod or (score or 0)>(mod['score'] or 0):
                mod.update(score=score,line=line,weight=factor,via=event['line'],impact=event['impact'])
            if advice and (not mod['advice'] or advice=='keep' or
                           (advice=='pause' and mod['advice']!='keep')):
                mod.update(advice=advice,why=why)
    for p,mod in mods.items():
        if not mod['blocked']:
            if not any(link['weight']>=60 for link in mod['links']):
                mod['blocked'] = 'reference'
            elif mod['advice']=='keep':
                mod['blocked'] = 'keep'
            elif ai and mod['advice']=='check':
                mod['blocked'] = 'review'
    allowed = {p for p,m in mods.items() if not m['blocked']}
    options = [(line,group & allowed) for line,group in jobs]
    for line,group in options:
        if not group:
            excluded.append(dict(line=line,reason='protected'))
    def preference(p):
        m = mods[p]
        return (m['advice']!='pause', -(m['score'] or 0), -sum(link['weight']>=60 for link in m['links']), p)
    order = sorted(allowed,key=preference)
    def solve(items, focused=False):
        selection, exact = minimum_cover([g for _,g in items],order)
        deferred=set()
        if focused:
            # A severe-only trial can also test an icon issue in the same Mod for free.
            # Count it once and don't tell the user to postpone evidence they can check now.
            deferred={n for n,g in options if n not in severe and g and g.isdisjoint(selection)}
            items=[(n,g) for n,g in options if n not in deferred]
        skipped = {item['line']:item['reason'] for item in excluded if item['line'] not in deferred}
        return dict(tokens=[active[p] for p in selection],exact=exact,
                    covered=sorted({n for n,g in items if g} - skipped.keys()),
                    branches=sum(bool(g) for _,g in items),total=len(items),deferred=sorted(deferred),
                    skipped=[dict(line=n,reason=r) for n,r in sorted(skipped.items())],unavailable=unavailable)
    plan=solve(options)
    # Keep cosmetic changes out of a focused first test for game, map or save loading failures.
    fatal={p['line'] for p in issues if p['effect']=='fatal_exit'}
    severe={p['line'] for p in issues if (p['impact'] or 0)>=80}
    if any(group and n in fatal for n,group in options):
        severe=fatal
    priority=None
    if any(group and n in severe for n,group in options) and any(group and n not in severe for n,group in options):
        smaller=solve([(n,g) for n,g in options if n in severe],focused=True)
        if len(smaller['tokens'])<len(plan['tokens']):
            priority=smaller
    for m in mods.values():
        m['selected']=m['token'] in plan['tokens']
    repeated = Counter()
    for issue in issues:
        for row in (issue, *issue['children']):
            if row.get('symptom'):
                repeated[row['symptom']] += row['count']
    return dict(mods=sorted(mods.values(),key=lambda m:(not m['selected'],m['line'] not in fatal,-(m['score'] or 0),m['pid'])),
                **({'repeated':dict(repeated)} if repeated else {}),
                problems=sorted(issues,key=lambda v:(v['line'] not in fatal,-(v['impact'] or 0),v['line'])),plan=plan,priority=priority,ai=ai)
