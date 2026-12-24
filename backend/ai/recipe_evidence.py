"""Correlate missing recipe parents with a launch list and both sides' actual XML definitions."""
from collections import defaultdict
import hashlib
from pathlib import Path
import re
import time

from lxml import etree

from backend.ai.log_def_evidence import _files, _xml, _inventory, _MAX_FILE, snapshot_assets
from backend.ai.log_issue_cards import _pid
from backend.ai.player_incident import DEF_NAME, PARENT
from backend.utils.logger import logger


def _tokens(context, path):
    # A subsequent launch can already have overwritten Latest_ModList. Prefer the matching run.
    from backend.managers import trial_lab
    if trial_lab._path(context).is_file():
        with Path(path).open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()[:16]
        runs = [run for run in trial_lab._load(context)['runs'] if any(
            name.endswith('-'+digest+'_Player.log') for name in run.get('logs', ()))]
        if len(runs)==1:
            return runs[0]['ids']
        if runs:
            return []
    order, assets = snapshot_assets(context,path)
    if not order:
        return []
    from backend.managers.order_workspace import _read
    return _read(Path(context.backup_dir)/'Latest_ModList.rml') or []


def _library(context, tokens):
    by_id = defaultdict(list)
    for mod in _inventory(context):
        by_id[_pid(mod.get('package_id'))].append(mod)
    active = {_pid(t):t for t in tokens}
    result = {}
    if len(active)!=len(tokens):
        return {}, {}
    for pid, copies in by_id.items():
        if not pid or len(copies)!=1 or copies[0].get('has_package_conflict'):
            continue
        mod = copies[0]
        token = active.get(pid, '').lower()
        if token.endswith('_steam'):
            mod = mod.get('coexist_workshop_variant') or mod
            if mod.get('store')!='workshop':
                continue
        if token.endswith('_local') and mod.get('store')=='workshop':
            continue
        path = Path(mod.get('path') or '')
        if (mod.get('disabled') or mod.get('state','present')!='present' or mod.get('isMissing')
                or not path.is_absolute() or str(path).startswith(('\\\\', '//'))):
            continue
        result[pid] = mod
    return active, result


def _scan(mod, candidates, parents, budget, deadline):
    # Declarations from older versions are corroborating content, not rules for the current game.
    root = Path(mod['path'])
    folders = [root/'Defs', root/'Common'/'Defs']
    folders.extend(p/'Defs' for p in sorted(root.iterdir(),reverse=True) if re.fullmatch(r'v?\d\.\d{1,2}',p.name))
    needles = tuple(s.encode('utf8') for s in (parents or candidates.keys()))
    found = set()
    for folder in folders[:16]:
        if not folder.is_dir() or not folder.resolve().is_relative_to(root.resolve()):
            continue
        for f in _files(folder,deadline):
            size = f.stat(follow_symlinks=False).st_size
            budget[0] -= 1
            if budget[0]<0 or budget[1]<size or time.monotonic()>deadline:
                raise TimeoutError
            if size>_MAX_FILE:
                continue
            with open(f.path,'rb') as stream:
                data = stream.read(size)
            budget[1]-=len(data)
            if not any(n in data for n in needles):
                continue
            try:
                xml = _xml(data)
            except etree.XMLSyntaxError:
                continue
            if xml.tag!='Defs':
                continue
            for item in xml.iterchildren('ThingDef'):
                if parents:
                    if item.get('Name') in parents:
                        found.add(item.get('Name'))
                else:
                    name = (item.findtext('defName') or '').strip()
                    if (name in candidates and item.get('ParentName')==candidates[name][0]
                            and item.find('recipeMaker') is not None):
                        found.add(name)
    if time.monotonic()>deadline:
        raise TimeoutError
    return found


def menu_art_owners(context, tokens, names):
    """Identify a local menu asset, never infer that its owner caused the reset."""
    names = {n for n in names if re.fullmatch(r'[\w-][\w.-]{0,109}',n) and '..' not in n}
    if not names or len(names)>16 or not tokens:
        return {}
    active, assets = _library(context,tokens)
    matches = defaultdict(set)
    deadline = time.monotonic()+3.0
    for pid in active.keys() & assets.keys():
        if time.monotonic()>deadline:
            return {}  # A partial scan cannot establish uniqueness.
        root = Path(assets[pid]['path'])
        folder = root/'Textures'/'UI'/'HeroArt'
        if not folder.is_dir() or not folder.resolve().is_relative_to(root.resolve()):
            continue
        # Enumerate a fixed subdirectory. Never construct a disk path from log text.
        for item in folder.iterdir():
            if time.monotonic()>deadline:
                return {}
            if (item.stem in names and item.suffix.lower() in ('.png','.dds','.jpg','.jpeg','.tga')
                    and not item.is_symlink() and item.is_file()):
                matches[item.stem].add(pid)
    return {name:dict(package_id=pid,name=(assets[pid].get('name') or pid)[:120])
            for name, owners in matches.items() if len(owners)==1 for pid in owners}


def _resolve(context, path, wanted, reset, tokens=None):
    active, assets = _library(context, _tokens(context,path) if tokens is None else tokens)
    pairs = defaultdict(set)
    for pid in active.keys() & assets.keys():
        for dep in assets[pid].get('dependencies_mods') or []:
            if not isinstance(dep,dict):
                continue
            other = _pid(dep.get('package_id'))
            if (other and other in assets and other not in active and not other.startswith('ludeon.')
                    and not any(_pid(a) in active for a in (dep.get('alternatives') or []))):
                pairs[pid].add(other)
    matches, sources = defaultdict(set), {}
    deadline, budget = time.monotonic()+3.0, [5000, 72*1024*1024]
    parents = {v[0] for v in wanted.values()}
    for pid, others in sorted(pairs.items()):
        children = _scan(assets[pid],wanted,None,budget,deadline)
        if not children:
            continue
        for provider in sorted(others):
            if provider not in sources:
                sources[provider] = _scan(assets[provider],{},parents,budget,deadline)
            for name in children:
                if wanted[name][0] in sources[provider]:
                    matches[name].add((pid,provider))

    grouped = defaultdict(list)
    for name, matches_for_name in matches.items():
        if len(matches_for_name)==1:
            grouped[next(iter(matches_for_name))].append((wanted[name][1],name,wanted[name][0]))
    def identity(pid):
        return dict(package_id=pid,name=(assets[pid].get('name') or pid)[:120])
    result = {}
    for (pid,provider),matched in sorted(grouped.items())[:6]:
        n,name,parent = min(matched)
        result[n] = dict(owner=identity(pid),provider=identity(provider),def_name=name,parent=parent,
                         parents=sorted({x[2] for x in matched})[:6], count=len(matched), reset_line=reset)
    return result


def recipe_candidates(context, filepath, blocks, reset, tokens=None):
    wanted = {}
    for block in blocks:
        n = (block.get('raw_lines') or [0])[0]
        msg = block.get('message','')
        # The XML shown in Player.log may wrap mid-description. The disk scan below
        # verifies the recipeMaker, parent and exact defName in the same ThingDef.
        if not 0<n<reset or block.get('level')!='ERROR' or 'Could not find parent node' not in msg:
            continue
        if '</ThingDef>' in msg and '<recipeMaker' not in msg:
            continue
        parent, name = PARENT.search(msg), DEF_NAME.search(msg)
        if parent and name and len(wanted)<512:
            wanted.setdefault(name[1], (parent[1],n))
    if not wanted:
        return {}
    try:
        return _resolve(context,filepath,wanted,reset,tokens)
    except Exception as exc:
        logger.debug('[日志溯源] 配方关联未完成 %s', type(exc).__name__)
        return {}
