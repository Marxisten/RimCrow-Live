"""Guardrails for the graph's small, independent test list."""
from collections import Counter, defaultdict
from pathlib import Path
import hashlib
import json

from backend.ai.diagnosis_report import ReportError
from backend.ai.log_graph import build_graph
from backend.ai.log_issue_cards import _pid
from backend.managers.order_workspace import _read
from backend.settings import settings


def _warnings(ctx):
    for value in (getattr(settings.config,'conflict_warning_pairs',{}) or {}).get(ctx.profile_id,[]):
        try:
            pair = json.loads(value)
        except (ValueError,TypeError):
            continue
        if isinstance(pair,list) and len(pair)==2 and all(isinstance(p,str) for p in pair):
            yield pair


def _signature(mod):
    # Never add an installation path to a report. Compare the actual selected instance.
    path = Path(mod['path'])
    def mtime(file):
        return file.stat().st_mtime_ns if file.is_file() else None
    identity = [mod.get(k) for k in ('store','source','workshop_id','path_hash','version','mod_version',
                                     'file_modify_time','file_size','local_version_id')]
    if mod.get('store') in ('self','local'):
        from backend.managers.local_versions import LocalVersions
        identity.append(mtime(LocalVersions(path,mod['package_id']).folder/'current'))
    values = [str(path).lower(),*identity,path.stat().st_mtime_ns,mtime(path/'About'/'About.xml'),
              mtime(path/'About'/'PublishedFileId.txt')]
    return hashlib.sha256(json.dumps(values,default=str).encode()).hexdigest()


def _current(manager, report, assets):
    from backend.managers.mgr_rules import resolve_mod_rules
    version = '.'.join(str(manager.context.game_version).split('.')[:2])
    rules = getattr(manager,'diagnosis_rules',None)
    active = {_pid(t):t for t in report['base']}
    targets = {m['package_id'] for row in report['issues'] for m in row['mods'] if m.get('package_id')}
    counts = Counter(_pid(m.get('package_id')) for m in assets)
    signatures, blocked, linked = {}, {}, defaultdict(set)
    missing = set(active) & targets
    for raw in assets:
        pid = _pid(raw.get('package_id'))
        if pid not in active:
            continue
        token = active[pid]
        mod, effective = resolve_mod_rules(rules,token,raw)
        if not mod:
            continue
        if raw.get('interlock_id') or mod.get('interlock_id'):
            linked[raw.get('interlock_id') or mod['interlock_id']].add(pid)
        if pid in targets:
            missing.discard(pid)
            if counts[pid]!=1 or raw.get('has_package_conflict') or mod.get('has_package_conflict'):
                blocked[pid]='duplicate'
            elif ((token.lower().endswith('_steam') and mod.get('store')!='workshop')
                  or (token.lower().endswith('_local') and mod.get('store')=='workshop')
                  or mod.get('disabled') or mod.get('isMissing') or mod.get('state','present')!='present'
                  or not mod.get('path') or not Path(mod['path']).is_dir()):
                blocked[pid]='missing'
            elif mod.get('source') in ('core','dlc') or mod.get('store') in ('core','dlc'):
                blocked[pid]='protected'
            else:
                signatures[pid] = _signature(mod)
        # A graph must not silently cascade to unrelated dependents. Keep every active
        # provider of a requirement, including alternative providers, in this conservative plan.
        dependencies = effective.get('dependencies') if effective else (mod.get('rules') or {}).get('dependencies')
        for dep in dependencies if dependencies is not None else (mod.get('dependencies_mods') or []):
            if isinstance(dep,str):
                dep = {'target_id':dep}
            if not isinstance(dep,dict) or dep.get('effective') is False:
                continue
            versions = dep.get('version_requirement')
            if versions and 'all' not in versions and version not in versions:
                continue
            for value in [dep.get('target_id') or dep.get('package_id'),*(dep.get('alternatives') or [])]:
                provider = _pid(value)
                if provider and provider!=pid and provider in targets:
                    blocked.setdefault(provider,'dependency')
    for chain in linked.values():
        if len(chain)>1:
            for p in chain:
                blocked.setdefault(p,'linked')
    for pid in missing:
        blocked[pid]='missing'
    return signatures,blocked


def with_graph(manager, report, assets=None):
    """Decorate a response in memory. Keep the DB compact and always re-evaluate trial eligibility."""
    report = dict(report)
    reason = ''
    blocked = {}
    if not report.get('base') or report['base']!=(_read(manager.platform_path) or []):
        reason='stale'
    elif 'instances' not in report and assets is None:
        # Pre-graph archives have no stored provenance. Keep them readable without new trial actions.
        reason='historical'
    else:
        try:
            if assets is None:
                from backend.database.dao import ModDAO
                assets=ModDAO.get_profile_mods(manager.context)
            signatures,blocked=_current(manager,report,assets)
            original = report.setdefault('instances',signatures)
            for pid,value in signatures.items():
                if value!=original.get(pid):
                    blocked[pid]='changed'
        except (OSError,ValueError,TypeError,KeyError,AttributeError):
            reason='inventory'
    report['graph'] = build_graph(report['issues'],report['base'],blocked=blocked,
                                  ignored=_warnings(manager.context),unavailable=reason,
                                  ai=report['source']=='assistant')
    return report


def validate_minimum(manager, report, base, ids, scope='plan'):
    if not base or report['base']!=base or _read(manager.platform_path)!=base:
        raise ReportError('平台清单已改变，请重新分析。')
    if scope not in ('plan','priority'):
        raise ReportError('无效的试跑范围。')
    plan=with_graph(manager,report)['graph'].get(scope)
    if not plan:
        raise ReportError('排查范围已变化，请重新分析。')
    remove=set(plan['tokens'])
    if not remove or ids!=[t for t in base if t not in remove]:
        raise ReportError('最小停用方案已变化，请重新核对模组、依赖和试跑清单。')
    return [t for t in base if t in remove]
