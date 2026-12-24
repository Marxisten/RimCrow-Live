"""Game-log cards. The model explains evidence but cannot invent lines, IDs or movement constraints."""
import re

from backend.ai.mod_log_evidence import _Owners

CORE = 'ludeon.rimworld'
HEADER = {
    'mods_reset': ('首次加载失败，游戏重置了 Mod 配置', '先保留启动前清单。重置后的启用列表不能代表报错时的环境。'),
    'blueprint_error': ('建筑蓝图生成失败', '缺少蓝图类型，请核对之前的建筑父定义错误。'),
    'recovery_failed': ('游戏重试加载失败', '重试未完成，后续功能可能没有初始化。'),
    'recovery_exception': ('重试时的异常', '堆栈显示重试期间的调用位置，首次失败原因需要另查。'),
    'after_reset': ('重置后的异常', '发生在启动失败之后。先排查加载失败，暂不能认定为独立冲突。'),
}


def wants_diagnosis(question, request=None):
    """Only the current turn can open a graph. Attachments and quoted log text are not intent."""
    if (request or {}).get('diagnose') is True:
        return True
    text = str(question or '').split('【引用日志')[0].strip().lower()[:1800]
    if not text or re.search(
        r'(?:不用|不要|别|无需|不需要|不必|暂不|没想).{0,6}(?:图谱|排查|诊断|排错|分析|画图|看报错)|只用文字|'
        r'\b(?:no graph|text only|do not diagnose)\b', text):
        return False
    if re.search(r'(?:图谱|排查图|暂停分|分数|评分).{0,10}(?:怎么|如何)(?:看|用|算|计算|判断)|'
                 r'^(?:请问|可以|我想知道|教我)?(?:要|能)?(?:怎么|如何)(?:批量|手动)?(?:启用|停用|禁用|关闭)(?:一个|多个|这个|本地)?\s*(?:mod|模组)[？?。!！\s]*$',text):
        return False
    explicit = re.search(
        r'排查|排错|排障|溯源|根因|诊断(?:一下|这|错误|日志|问题)|分析.{0,18}(?:错误|警告|日志|异常|问题|原因|红字|黄字|冲突|崩溃)|'
        r'^(?:请|帮我|再|继续|只)*(?:一键分析|分析一下|分析|排错|诊断|检查(?:一下|就行|日志|游戏日志)?)[。！! ]*$|'
        r'(?:日志|debug|调试).{0,14}(?:一直|反复|关不掉|无法关闭|不停|刷屏|弹出)|'
        r'看.{0,8}(?:异常|报错|冲突|红字|黄字)|(?:报错|异常|失败|崩溃|红字|冲突).{0,6}原因|'
        r'定位.{0,8}(?:报错|问题|错误|原因)|(?:怎么|如何|帮我|建议|需要|能不能).{0,10}(?:解决|修复|修好|处理|排除|试停|停用|关停)|'
        r'查.{0,5}(?:原因|冲突|报错)|找出.{0,8}(?:冲突|问题|原因)|(?:生成|给出|显示|画).{0,6}(?:排查图|图谱)|'
        r'\b(?:troubleshoot\w*|diagnose|root cause|how (?:do i|to) fix|debug (?:this|my)|analy[sz]e (?:these|the|my) logs?)\b', text)
    if re.search(r'^(?:请|帮我|麻烦|先|给我|只|就|仅|能不能|可以|一下|\s)*(?:翻译|解释|介绍|科普|讲讲|什么是|请问什么是)|'
                 r'什么意思|是什么含义|区别是什么|有什么区别|怎么翻译|翻译(?:成|为|一下)|翻成中文|(?:英语|中文|英文)怎么说|'
                 r'(?:只|仅)(?:需要|想)?(?:看|问|了解|解释|翻译)|^(?:translate|explain|what does|what is)\b', text):
        return bool(explicit and re.search(r'并|再|同时|以及|然后|还要|也帮|顺便|and ',text))
    if explicit:
        return True
    if (request or {}).get('followup') is True:
        short = re.sub(r'[，,。？！?!\s]+','',text)
        if re.fullmatch(
            r'(?:那|然后|再|所以|还有|具体|接着|先|到底|现在|这次|那就|请|帮我|停了|关了|停用后|试过了)*'
            r'(?:怎么办|怎么弄|怎么改|为什么|哪个|哪几个|哪些|是谁|谁的|什么mod|什么模组|和谁|能关|哪个先|'
            r'(?:先关|关|还要关|再关|还要停|先停|停用)(?:哪一个|哪个|谁|哪些)?|哪些要停|还没好|还有问题|'
            r'还是不行|还是一样|还是这样|又出现了|还在报|没用|没解决|没好|下一个|下一步|继续|复测|试跑|'
            r'原因|怎么验证|怎么排|剩下的|其他的|whatnext|whichone|stillbroken)(?:呢|吗|呀|吧|了)?',short):
            return True
        names = request.get('previous_names')
        if isinstance(names,list) and (q:=re.fullmatch(r'那?(.{2,90})呢',short)):
            if any(isinstance(n,str) and q[1] in re.sub(r'\s+','',n.lower()) for n in names[:80]):
                return True
    return bool(re.search(
        r'(?:启动|加载|进图|读档|进游戏|游戏).{0,14}(?:停止运行|意外退出|异常退出|自己退|直接退|自动退|秒退)|'
        r'(?:哪个|哪些|什么)\s*(?:mod|模组).{0,8}(?:有问题|惹的|坏了|出错)|'
        r'(?:失败|出错|出问题).{0,12}(?:哪个|那个|哪些|什么|哪一个)\s*(?:mod|模组)|'
        r'报错|刷(?:红|黄)|红字|黄字|闪退|崩溃|报红|卡死|黑屏|白屏|死机|无法进入|进不去|打不开|启动不了|卡在|'
        r'(?:地图|读档|存档|游戏|加载|开局|进图|生成|启动|模组|mod|世界).{0,12}(?:失败|报错|不动|不了|卡住|异常|出错|无响应|没(?:有)?反应|出问题)|'
        r'(?:不能|无法|不让).{0,6}(?:打开|启动|加载|读档|生成|进图|开局)|'
        r'(?:哪个|什么|哪些|为什么|谁|是否|是不是|有没|怎么).{0,22}(?:导致|引起|冲突|不兼容|异常|出错|失败|停用|试停)|'
        r'(?:异常|错误|冲突|不兼容|卡顿|掉帧|加载慢|出问题).{0,16}(?:怎么|原因|导致|怎么办|帮我|哪里|什么|哪个|为什么)|'
        r'(?:建不了|生成不了|进不了|载入不了)(?:地图|世界|游戏|存档)|(?:地图|世界).{0,6}生成不出|(?:没法|无法|不能)开(?:新档|局)|'
        r'\b(?:crash(?:ing|es|ed)?|freezes?|won.t (?:start|load)|cannot load|which mod (?:causes?|breaks?)|'
        r'failed to (?:start|load|launch)|which mods? (?:should|can) i (?:disable|remove))\b', text))


def _text(value, limit=200):
    return ' '.join(value.split())[:limit] if isinstance(value, str) else ''


def _pid(value):
    return _text(value, 160).lower().removesuffix('_steam').removesuffix('_local')


def _targets(mod, key, version):
    for item in mod.get(key) or []:
        if isinstance(item, dict):
            versions = item.get('version_requirement') or ['all']
            if 'all' in versions or version in versions:
                yield _pid(item.get('package_id'))


def enrich_issues(rows, mods, game_version, *, positions=None, limit=80):
    """Attach a small set of verified inventory matches, never full local paths or the whole library."""
    version = '.'.join(str(game_version).split('.')[:2])
    library = {_pid(m.get('package_id')): m for m in mods if m.get('package_id') and not m.get('isMissing')}
    if not library:
        return
    owners = _Owners(library.values())
    for row in rows[:limit]:
        if row.get('symptom')=='menu_art':
            pid = (row.get('menu_owner') or {}).get('package_id')
            if pid in library:
                row['matched_mods'] = [dict(package_id=pid,name=_text(library[pid]['name'],120))]
            continue
        if row.get('event')=='patch_failure' and row.get('patch_source'):
            source = row['patch_source']
            pid = owners.names.get(source['name'].strip().lower())
            if pid and source.get('workshop'):
                declared = str(library[pid].get('workshop_id') or '')
                if (declared and declared != source['workshop']) or owners.workshop.get(source['workshop'],pid)!=pid:
                    continue
            if pid:
                row['matched_mods'] = [dict(package_id=pid,name=_text(library[pid]['name'],120))]
            continue
        if row.get('event')=='fatal_exit' and row.get('crash'):
            from backend.ai.crash_evidence import match_crash
            match_crash(row,owners,library)
            continue
        if row.get('event')=='recipe_parent' and row.get('recipe'):
            fact=row['recipe']
            row['matched_mods']=[m for m in (fact['owner'],fact['provider']) if m['package_id'] in library]
            continue
        message = row.get('message_preview', '')
        info = row.get('assemblies')
        if info:
            # Map each filename once. Multiple DLLs often belong to a single prerequisite.
            owner = owners.assemblies.get(info['consumer'].lower())
            ids = [owner] + [owners.assemblies.get(lib.lower()) for lib in info['dependencies']]
            info['owner'] = owner
        else:
            ids = [p for p in owners.explicit(message) if p]
            # Keep explicit names separate from incidental frame/patch mentions.
            if ids:
                row['explicit_mods'] = list(dict.fromkeys(ids))[:6]
            ids.extend(_pid(x) for x in row.get('suspect_mods', []))
            ids.extend(owners.assemblies.get(dll[:-4].lower()) for dll in row.get('trace_dlls',{}))
            # Distinguish the reporter and the affected content from the throwing method.
            reporting = message.startswith('[Loading Progress] Could not execute post-long-event action')
            if reporting:
                row['observer'] = 'ilyvion.loadingprogress'
                content = message.partition('working on content from ')[2]
                row['affected'] = list(dict.fromkeys(p for p in owners.explicit(content) if p))
                row['explicit_mods'] = []
            initializing = re.search(r'Error while instantiating a mod of type ([\w.+]+):', message)
            # Patch registrations (POSTFIX, PREFIX) are not direct callers.
            for index,line in enumerate(row.get('stack_preview', '').splitlines()):
                match = re.match(r'^(?:at )?([\w.+]+)(?:\(|$)', line.strip())
                if match and not match[1].startswith(('Waylith.', 'RimWorldWaylith.')):
                    pid = owners.frame_owner(match[1] + '.')
                    if pid:
                        ids.append(pid)
                        if index==0 and not reporting and pid in library:
                            if initializing and owners.frame_owner(initializing[1]+'.')==pid:
                                row['initialization_owner']=pid
                            elif re.search(r'\b(?:MissingMethod|MissingField|TypeLoad)Exception\b',message):
                                row['failing_method_owner']=pid
        ids = list(dict.fromkeys(p for p in ids if p in library))[:6]
        if not ids:
            continue
        row['matched_mods'] = [{'package_id': pid, 'name': _text(library[pid].get('name'), 120) or pid} for pid in ids]
        if row.get('event') in ('mods_reset','recovery_exception','after_reset','recovery_failed'):
            continue
        incompatible, constraints, pairs = set(), set(), set()
        for pid in ids:
            m = library[pid]
            for key in ('dependencies_mods', 'load_after_mods', 'load_before_mods', 'incompatible_mods'):
                for other in _targets(m, key, version):
                    if other not in ids or other == pid:
                        continue
                    if key == 'incompatible_mods':
                        incompatible.update([pid, other])
                        pairs.add(tuple(sorted((pid, other))))
                    else:
                        constraints.add((other, pid) if key == 'load_before_mods' else (pid, other))
        if len(ids) == 2 and re.search(r'\b(?:incompatible|conflicts?)\s+with\b|不兼容', message, re.I):
            if not incompatible:
                row['conflict_basis'] = 'message'
            incompatible.update(ids)
            pairs.add(tuple(sorted(ids)))
        if incompatible and not row.get('observer'):
            row['conflict_mods'] = sorted(incompatible)
            row['conflict_pairs'] = [list(pair) for pair in sorted(pairs)]
        if info:
            # Errors alone do not establish ordering. Only act on inversions in the pre-launch snapshot.
            info['positions'] = {p: positions[p] for p in ids if positions and p in positions}
            constraints = {(p,q) for p,q in constraints if p == info['owner'] and positions
                           and p in positions and q in positions and positions[p] < positions[q]}
        if constraints:
            row['order_rules'] = [dict(package_id=p, after=q) for p, q in sorted(constraints)]


def _card(row, suggestion):
    line = row['target_line']
    event = row.get('event', '')
    fallback, note = HEADER.get(event, ('', ''))
    level = 'WARNING' if row.get('level') in ('WARNING', 'WARN') else 'ERROR'
    source = _text(row.get('message_preview'), 100)
    title = _text(suggestion.get('title'), 90) or fallback or source or f'日志 #{line}'
    if event == 'after_reset':
        if 'null texture passed to GUI.DrawTexture' in source:
            fallback = '调试界面绘制时贴图为空'
        elif 'KeyBindingDef.get_JustPressed' in row.get('stack_preview', ''):
            fallback = '游戏读取按键时发生空引用'
        else:
            fallback = source or fallback
        title = _text(suggestion.get('title'), 70) or fallback
    reason = _text(suggestion.get('reason')) or note
    cause = 'other' if suggestion.get('cause') == 'other' and reason else 'unknown'
    moves, mods = [], {}
    def add(m, role):
        pid = _pid(m.get('package_id'))
        if pid:
            mods[pid] = dict(package_id=pid, name=_text(m.get('name'), 120) or pid, role=role)
    for mod in row.get('matched_mods', []):
        add(mod, 'related')
    # A model may narrow a directly matched row, never supply a new clickable identity.
    requested_mods = suggestion.get('mods')
    if isinstance(requested_mods, list):
        for request in requested_mods[:12]:
            if isinstance(request, dict) and request.get('role') == 'suspect' and reason:
                pid = _pid(request.get('package_id'))
                if pid in mods:
                    mods[pid]['role'] = 'suspect'
    info = row.get('assemblies')
    conflicts = set(row.get('conflict_mods', [])) & mods.keys()
    if len(conflicts) >= 2:
        cause = 'conflict'
        for pid in conflicts:
            mods[pid]['role'] = 'conflict'
        reason = reason or '日志或本地规则列出了不兼容关系。请核对是否同时启用。'
    elif info:
        count = info['type_count']
        title = f"程序集加载失败，{count} 个类型无法解析"
        cause = 'other'
        reason = '核对主体与前置的版本和加载情况，暂不能判断为冲突。'
        owner = info.get('owner')
        for pid in mods:
            mods[pid]['role'] = 'related' if pid == owner else 'dependency'
        if not owner:
            reason = f"{info['consumer']} 的所属 Mod 待确认。请核对前置和版本。"
        for rule in row.get('order_rules', []):
            if rule['package_id'] == owner and {owner, rule['after']} <= mods.keys():
                moves.append(rule)
        if moves:
            cause = 'order'
            positions = info['positions']
            anchor = max(positions[m['after']] for m in moves)
            reason = f"启动前主体第 {positions[owner]} 位，前置第 {anchor} 位。先将主体移到前置后，再复测类型错误。"
    elif suggestion.get('cause') == 'order':
        # Model-proposed edges are restricted to directions corroborated by installed metadata.
        requested = suggestion.get('moves')
        if isinstance(requested, list):
            for rule in row.get('order_rules', []):
                if rule in requested and {rule['package_id'], rule['after']} <= mods.keys():
                    moves.append(rule)
                    mods[rule['after']]['role'] = 'dependency'
        if moves:
            cause = 'order'
    fact = row.get('def_evidence') or {}
    definition = fact.get('definition') or {}
    if fact:
        title = f"{fact['def_name']} 缺少父定义 {fact['parent']}"
        if definition:
            add(definition, 'suspect')
            if fact.get('category_patch'):
                add(fact['category_patch'], 'patch')
            if definition.get('parent_in_core'):
                add(dict(package_id=CORE, name='Core'), 'dependency')
                a, b = definition['position'], definition['core_position']
                if a < b:
                    cause = 'order'
                    moves = [dict(package_id=definition['package_id'], after=CORE)]
                    reason = f'启动前清单中子项第 {a} 位，父定义所在的 Core 第 {b} 位。疑似顺序问题，需重启验证。'
                    if fact.get('category_patch'):
                        reason += '分类补丁添加了建造类别，尚不能据此判定补丁冲突。'
    if cause == 'unknown' and suggestion.get('cause') in ('order', 'conflict'):
        reason = '目前缺少可核对的先后顺序或不兼容证据，请先排查。'
        title = fallback or source or f'日志 #{line}'
    if cause == 'unknown' and not reason:
        reason = '仅确认调用位置，具体原因待查。' if mods else '日志证据不足，暂不建议调整。'
    if row.get('observer'):
        for pid,mod in mods.items():
            mod['role']='observer' if pid==row['observer'] else 'affected' if pid in row.get('affected',()) else 'related'
        reason='进度工具在记录加载异常。内容来源和报告工具都不能单独证明是谁引发了问题。'
        moves=[]
        cause='unknown'
    elif row.get('initialization_owner') in mods and cause not in ('conflict','order'):
        for pid,mod in mods.items():
            mod['role']='suspect' if pid==row['initialization_owner'] else 'related'
        cause='other'
        reason='初始化失败的类型与首个调用来自同一程序集。请先核对版本和依赖，再单独复测。'
    # A recommendation is a comment on one verified identity, never an executable action.
    if isinstance(requested_mods, list):
        for request in requested_mods[:12]:
            if not isinstance(request, dict):
                continue
            pid = _pid(request.get('package_id'))
            why = _text(request.get('why'), 150)
            advice = request.get('recommendation')
            if pid in mods and advice in ('pause','keep','check') and why:
                mods[pid].update(recommendation=advice, why=why)
    extra = {}
    if event=='fatal_exit':
        info = row['crash']
        pid = row.get('crash_owner')
        title = '游戏已崩溃退出'
        reason = '已核对本次崩溃包。暂时无法将崩溃位置唯一对应到某个 Mod。'
        if pid in mods:
            title = f"{mods[pid]['name']} 调用时游戏崩溃"
            reason = f"崩溃位置和紧邻的调用都指向 {mods[pid]['name']}。先单独试停，复测时另看启动错误是否仍在。"
        for ident,m in mods.items():
            m['role']='suspect' if ident==pid else 'related'
        extra.update(event=event,location=f"summary.txt:{info['source_line']}", log_sha256=info['log_sha256'],
                     crash_time=info['time'])
        moves,cause=[], 'other'
    elif event=='patch_failure':
        for m in mods.values():
            m['role']='related'
        title = '补丁未生效 · '+_text(row['patch_source']['name'],60)
        reason = '该 Mod 的补丁没有成功应用。先核对补丁目标和前置，尚不能认定为启动失败的原因。'
        moves,cause=[], 'other'
    elif event=='recipe_parent':
        info = row['recipe']
        owner,provider=info['owner'],info['provider']
        for ident,m in mods.items():
            m['role']='suspect' if ident==owner['package_id'] else 'dependency'
        title = f"配方缺少父定义 · {info['count']} 项"
        reason = (f"{owner['name']} 的配方引用了 {provider['name']} 中的定义，启动清单未启用后者。"
                  '先单独试停扩展，核对启动能否恢复。两处错误的因果关系仍待验证。')
        moves,cause=[], 'other'
    elif event in ('mods_reset','recovery_exception','recovery_failed','after_reset'):
        for m in mods.values():
            m['role']='related'
        moves,cause=[], 'unknown'
        if row.get('symptom')=='menu_art':
            title='重置后反复读取菜单背景失败'
            reason=('已找到对应的本地图片。先保留该 Mod，排查重置前的报错。' if row.get('matched_mods')
                    else '未确认这张背景图来自哪个 Mod。先检查重置前的报错。')
        elif row.get('symptom')=='screenshot_key':
            title='重置后截图快捷键持续报错'
            reason='游戏在检查截图按键时出错。先排查首次加载失败。'
        if event=='mods_reset' and row.get('recovery_failed_line'):
            title='启动失败，重置后仍未恢复'
            if 'RecipeDefGenerator.SetIngredients' in row.get('stack_preview',''):
                title='配方生成失败，重试未恢复'
            reason=f"游戏重置了加载配置，随后在 #{row['recovery_failed_line']} 放弃重试。调用栈中的 Mod 仍需单独核对。"
        elif event=='recovery_exception':
            reason='重试阶段发生异常。可核对调用位置，暂不据此认定首次加载失败的原因。'
    if event in ('fatal_exit','recipe_parent','patch_failure','mods_reset','recovery_exception','recovery_failed','after_reset'):
        for m in mods.values():
            if m.get('recommendation')=='pause' and m['role']!='suspect':
                m.pop('recommendation')
                m.pop('why',None)
    return dict(target_line=line, ref=row.get('ref',''), level=level, title=title, reason=reason, **extra,
                evidence=_text(row.get('message_preview'), 500),
                repeat_count=row.get('repeat_count',1), cause=cause, mods=list(mods.values()), moves=moves)


def build_log_issues(attachments, suggestions):
    """Join replies to the exact game-log attachment, falling back to local evidence for plain text."""
    hints = {}
    for hint in (suggestions[:80] if isinstance(suggestions, list) else []):
        if isinstance(hint, dict) and str(hint.get('target_line')).isdigit():
            hints[str(hint['target_line'])] = hint
    for attachment in attachments or []:
        facts = getattr(attachment, 'facts', {}) or {}
        if getattr(attachment, 'type', '') != 'diagnosis_context' or facts.get('source_type') != 'game':
            continue
        cards = []
        # Never lose explicit selections, the verified launch chain, or a later model citation
        # just because the input budget held more rows than the display limit.
        rows = facts.get('errors') or []
        if len(rows)>80:
            def rank(r):
                if r.get('selected') or r.get('event') in ('fatal_exit','mods_reset','recovery_exception','recovery_failed','recipe_parent'):
                    return 0
                if str(r.get('target_line')) in hints:
                    return 1
                return 2 if r.get('matched_mods') or r.get('def_evidence') else 3
            rows = sorted(rows,key=rank)
        for row in rows[:80]:
            if row.get('level') not in ('ERROR','EXCEPTION','WARNING','WARN','FATAL') or (
                    not row.get('target_line') and row.get('event')!='fatal_exit'):
                continue
            hint = hints.get(str(row['target_line']), {})
            card = _card(row, hint)
            # A cross-reference from the model remains a hypothesis. It cannot change score or trial eligibility.
            linked = hint.get('related_lines')
            if isinstance(linked, list):
                card['related_lines'] = list(dict.fromkeys(n for n in linked[:8]
                    if type(n) is int and row['target_line'] < n <= 2**31))
            cards.append(card)
        # Keep evidenced, actionable causes and selected rows ahead of unassigned noise.
        preferred = {r.get('target_line') for r in rows if r.get('selected')}
        reset = {r.get('target_line') for r in rows if r.get('event') == 'mods_reset'}
        return sorted(cards, key=lambda c: (c.get('event')!='fatal_exit', c['cause'] != 'order', c['cause'] != 'conflict',
                                            c['target_line'] not in preferred, c['target_line'] not in reset,
                                            not c['mods']))
    return []
