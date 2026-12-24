"""Keep the original RimWorld error, loading failure and later symptoms distinct."""
import re

from backend.utils.player_log import useful_frames
from backend.utils.logger import logger

REF = re.compile(r"^\s*\[Ref ([\da-fA-F]{8})\]", re.MULTILINE)
EXCEPTION_LINE = re.compile(r'^(?:The exception was: |(?:[\w+]+\.)+[\w]+Exception: |---> )')
PARENT = re.compile(r'Could not find parent node named "([^"]{1,120})" for node "ThingDef"')
DEF_NAME = re.compile(r"<defName>\s*([\w.-]{1,150})\s*</defName>")
CATEGORY = re.compile(r"<designationCategory>\s*([\w.-]{1,150})\s*</designationCategory>")
FRAME = re.compile(r'^\s*at\s+(?:\([^)]*\)\s+)?([\w.+<>]+)\s*\(', re.MULTILINE)
ENGINE = ('UnityEngine.', 'System.', 'Verse.', 'RimWorld.', 'Waylith.', 'RimWorldWaylith.', 'Mono.', 'HarmonyLib.')
RESET = 'Resetting mods config and trying again'
GIVE_UP = 'Could not recover from errors loading play data'
BLUEPRINT = 'Tried creating build blueprint for thing that has no blueprint class assigned'
DRAW = 'null texture passed to GUI.DrawTexture'
MENU_ART = re.compile(r"^Could not load Texture2D at 'UI/HeroArt/([\w.-]{1,110})'")
PATCH = re.compile(r'^\[(.{1,180}) - Start of stack trace\]$')
PATCH_SOURCE = re.compile(r'^Source file: [^\r\n]{0,1024}?workshop/content/294100/([0-9]{1,18})/',re.M|re.I)
_DLL = re.compile(r'^\s*at\s+([\w.+<>$\x60/]+)\(.*?\).*?\bin\s+([\w.-]{1,120}\.dll)(?=[:\s]|$)', re.I)


def _callers(block):
    # The first mod frame can be well below the four-line UI preview. Only real frames
    # with an assembly qualify. Harmony patch registrations are not callers.
    result = {}
    for line in block['details'][:48000].splitlines():
        found = _DLL.match(line[:1400])
        if not found or found[1].startswith(ENGINE) or found[2].lower().startswith(('assembly-csharp.', 'system.')):
            continue
        result.setdefault(found[2], found[1][:150])
        if len(result) == 4:
            break
    return result


TYPE_FAILURE = 'ReflectionTypeLoadException getting types in assembly '
CONSUMER = re.compile(re.escape(TYPE_FAILURE) + r'([\w.+-]{1,120})\s*:')
TYPE_REFERENCE = re.compile(r"Could not load type '([^'\r\n]{1,250})' from assembly '([\w.+-]{1,120})(?:,|')")


def assembly_evidence(block):
    if TYPE_FAILURE not in block['message']:
        return None
    match = CONSUMER.search(block['message'])
    if not match:
        return None
    # The runtime prints each missing type both before the trace and below it as a nested exception.
    refs = dict.fromkeys(TYPE_REFERENCE.findall(block['details'][:128000]))
    if refs:
        return dict(consumer=match[1], dependencies=list(dict.fromkeys(lib for _, lib in refs))[:8],
                    type_count=len(refs), examples=[name for name, _ in refs][:3])


def ref_id(block):
    match = REF.search(block.get('details') or '') or REF.search(block.get('message') or '')
    return match[1].upper() if match else ''


def draw_caller(block):
    if DRAW not in (block.get('message') or ''):
        return ''
    return next((f for f in useful_frames(block.get('details') or '') if not f.startswith(ENGINE)), '')


def building_candidate(text):
    """Only a concrete, buildable ThingDef missing its inherited building data fits this symptom."""
    match = PARENT.search(text)
    if not match or not re.search(r'<ThingDef\b', text) or '</ThingDef>' not in text:
        return None
    if re.search(r'<ThingDef\b[^>]*\bAbstract\s*=\s*["\']true["\']|<building[\s/>]', text, re.I):
        return None
    name, category = DEF_NAME.search(text), CATEGORY.search(text)
    if name and category:
        return dict(def_name=name[1], parent=match[1], category=category[1], missing_building=True)


def _line(block):
    return (block.get('raw_lines') or [0])[0]


def _anchors(blocks):
    """Bounded evidence, indexed by physical line even if the viewer merged repeats."""
    recent = {}
    candidates = {}
    chain = {}
    consumers = set()
    reset_line = failed_line = 0
    for b in blocks:
        msg = b['message']
        line = _line(b)
        if RESET in msg:
            reset_line = line
            chain[line] = ('mods_reset', b)
            chain.update(recent)
            if 'NewFrameDef_Thing' in b['details']:
                chain.update(candidates)
        elif GIVE_UP in msg:
            failed_line = line
            chain[line] = ('recovery_failed', b)
        elif failed_line and 0 < line - failed_line < 120 and 'Exception from asynchronous event' in msg:
            chain[line] = ('recovery_exception', b)
            failed_line = 0
        elif TYPE_FAILURE in msg and len(consumers) < 6:
            info = assembly_evidence(b)
            if info and info['consumer'] not in consumers:
                chain[line] = ('assembly_types', b)
                consumers.add(info['consumer'])
        elif BLUEPRINT in msg:
            recent = {line: ('blueprint_error', b)}
        elif 'Could not find parent node' in msg and len(candidates) < 4 and building_candidate(msg):
            candidates[line] = ('building_candidate', b)
        if len(chain) >= 24:
            break
    return chain, reset_line


def keep_evidence(blocks, limit):
    """Keep startup anchors and bounded original evidence even after a very long Update loop."""
    chain, _ = _anchors(blocks)
    keep = {line: b for line, (_, b) in chain.items()}
    for b in blocks:
        if len(keep) >= 64:
            break
        msg = b['message']
        if (BLUEPRINT in msg or ('Could not find parent node' in msg and building_candidate(msg))
                or (b['level'] == 'ERROR' and ref_id(b) and 'Duplicate stacktrace' not in b['details'])):
            keep[_line(b)] = b
    # Reserve room separately so unrelated exceptions cannot evict every definition or patch.
    if limit >= 2048:
        recipes, patches = 0, set()
        for b in blocks:
            msg = b['message']
            if recipes<512 and '<recipeMaker' in msg and PARENT.search(msg):
                keep[_line(b)] = b
                recipes += 1
            elif len(patches)<64 and PATCH.fullmatch(msg) and msg not in patches:
                keep[_line(b)] = b
                patches.add(msg)
    tail = blocks[-max(1, limit - min(len(keep), limit // 2)):]
    first = _line(tail[0])
    return [keep[i] for i in sorted(keep) if i < first][:limit - len(tail)] + tail


def _resolve(context, filepath, candidates):
    """Evidence lookup is best effort. The stack remains usable with no inventory or backup."""
    if not candidates:
        return
    try:
        from backend.ai.log_def_evidence import resolve_def_evidence, snapshot_assets
        from backend.ai.log_patch_evidence import find_category_patch
        snapshot = snapshot_assets(context, filepath)
        found = resolve_def_evidence(context, filepath, candidates, snapshot=snapshot)
        for candidate in candidates:
            owner = found.get(candidate['def_name'])
            if owner:
                candidate['definition'] = owner
                patch = find_category_patch(snapshot, candidate, owner)
                if patch:
                    candidate['category_patch'] = patch
    except Exception as exc:
        logger.debug("[日志溯源] 本地定义核对不可用 %s", type(exc).__name__)


def prepare_player_evidence(context, filepath, blocks, selected=None):
    """Annotate copies, never the shared browsing cache. Keep explicitly selected rows first."""
    rows = list(blocks if selected is None else selected)
    if not rows:
        return []
    chain, reset = _anchors(sorted(blocks, key=_line))
    chosen = {_line(b) for b in rows} if selected is not None else set()
    failed = next((n for n, (kind, _) in chain.items() if kind=='recovery_failed' and n>reset), None)
    recipes, art_owners, tokens = {}, {}, None
    def menu_name(block):
        match = MENU_ART.match(block['message'])
        if match and 'UI_BackgroundMain.DoOverlay' in block['details']:
            return match[1]

    if reset:
        names = set()
        for block in rows:
            if _line(block)>reset and (name := menu_name(block)):
                names.add(name)
                if len(names)>16:
                    break
        if names:
            try:
                from backend.ai.recipe_evidence import _tokens, menu_art_owners
                tokens = _tokens(context,filepath)
                art_owners = menu_art_owners(context,tokens,names)
            except Exception as exc:
                logger.debug('[日志溯源] 菜单资源未核实 %s', type(exc).__name__)
    if (reset and (not chosen or max(chosen)>=reset)
            and 'RecipeDefGenerator.SetIngredients' in chain[reset][1]['details']):
        from backend.ai.recipe_evidence import recipe_candidates
        recipes = recipe_candidates(context, filepath, blocks, reset,tokens)
    if selected is not None:
        repeats = {ref_id(b) for b in rows if 'Duplicate stacktrace' in b['details']} - {''}
        for block in blocks:
            if not repeats:
                break
            ref = ref_id(block)
            if ref in repeats and 'Duplicate stacktrace' not in block['details'] and FRAME.search(block['details']):
                repeats.remove(ref)
                if _line(block) not in chosen:
                    rows.append(block)
        # A manually selected symptom gets only the bounded preceding failure, not a new global scan.
        last = max(chosen)
        if reset and last >= reset:
            rows.extend(b for i, (kind, b) in chain.items() if i not in chosen and
                        (i <= last or kind in ('recovery_failed', 'recovery_exception')))
            rows.extend(b for b in blocks if _line(b) in recipes and _line(b) not in chosen)
    result, candidates = [], []
    for block in rows:
        line = _line(block)
        row = dict(block)
        if line in chain:
            row['event'] = chain[line][0]
            if row['event'] in ('mods_reset', 'recovery_exception'):
                row['trace_dlls'] = _callers(block)
            if row['event']=='mods_reset' and failed:
                row['recovery_failed_line'] = failed
            if row['event']=='recovery_exception' and reset and reset < line:
                row['reset_line'] = reset
            if row['event'] == 'building_candidate':
                row['def_evidence'] = building_candidate(row['message'])
                candidates.append(row['def_evidence'])
        elif line in recipes:
            row.update(event='recipe_parent', recipe=recipes[line])
        elif (match := PATCH.fullmatch(row['message'].strip())) and 'PatchOperation' in row['details']:
            # A failed XML operation identifies its author, not the cause of a later startup failure.
            # Keep only the workshop number from the path. Never pass the local directory to the model.
            details = row['details'][:16000].replace('\\','/')
            source = PATCH_SOURCE.search(details)
            row.update(event='patch_failure', patch_source=dict(name=match[1], workshop=source[1] if source else ''))
        elif reset and line > reset and (name := menu_name(block)):
            row.update(event='after_reset',reset_line=reset,symptom='menu_art',
                       menu_owner=art_owners.get(name))
        elif reset and line > reset and (DRAW in row['message'] or 'Root level exception in Update' in row['message']):
            row.update(event='after_reset',reset_line=reset)
            if 'KeyBindingDef.get_JustPressed' in row['details'] and 'ScreenshotTaker.Update' in row['details']:
                row['symptom']='screenshot_key'
            elif DRAW in row['message'] and 'DebugWindowsOpener.DrawButtons' in row['details']:
                row['symptom']='toolbar'
        if TYPE_FAILURE in row['message']:
            info = assembly_evidence(row)
            if info:
                row.update(event='assembly_types', assemblies=info)
        if line in chosen:
            row['_selected'] = True
        result.append(row)
    _resolve(context, filepath, candidates)
    return result
