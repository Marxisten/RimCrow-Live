"""Round-trip reversible human-operated suggestions against local evidence."""
from pathlib import Path
from types import SimpleNamespace
import hashlib
import json
import time

import pytest
from tests.test_platform_order import context, CORE, ORIGINAL
from backend.managers import diagnosis_history as history, trial_lab
from backend.managers.mgr_platform_order import PlatformLoadOrderManager
from backend.managers.mgr_game_logs import GameLogManager
from backend.managers.game_log_archive import _capture
from backend.ai.diagnosis_report import parse_document, make_cards, FORMAT

HEAD = '2026-12-22 12:30:01 ERROR [Verse] '
BODY = """ReflectionTypeLoadException getting types in assembly SkyAddon: failed
Could not load type 'Magic.Spell' from assembly 'Magic, Version=1.2.3'.
2026-12-22 12:30:02 ERROR [Verse] Could not find a type named SkyAddon.Talent
2026-12-22 12:30:03 ERROR [Verse] Exception loading def from file ABC.xml: Could not find type named SkyAddon.Fire
2026-12-22 12:30:04 ERROR [Verse] Could not find type named SkyAddons.Different
2026-12-22 12:30:04 WARN [Verse] unrelated texture
2026-12-22 12:30:05 ERROR [Verse] Exception ticking
[Ref AABBCCDD]
    at SkyAddon.Talent.Tick()
"""


@pytest.fixture
def env(context, tmp_path, monkeypatch):
    manager = PlatformLoadOrderManager(context)
    manager.save_active_mods(ORIGINAL)
    reader = GameLogManager(context)
    path = tmp_path / 'Player.log'
    path.write_text(HEAD + BODY, encoding='utf8')
    assets = []
    for pid, assembly in [('example.source','SkyAddon'),('example.magic','Magic')]:
        root = tmp_path / pid
        (root/'Assemblies').mkdir(parents=True)
        (root/'Assemblies'/f'{assembly}.dll').touch()
        assets.append(dict(name=assembly, package_id=pid, path=str(root), store='workshop'))
    monkeypatch.setattr(reader, 'get_log_files', lambda: [dict(name='Player.log', path=str(path))] if path.is_file() else [])
    monkeypatch.setattr(reader, 'resolve_log_file_path', lambda name: str(path) if name=='Player.log' else '')
    monkeypatch.setattr('backend.database.dao.ModDAO.get_profile_mods', lambda c: assets)
    return SimpleNamespace(manager=manager, reader=reader, path=path, assets=assets, ctx=context,
                           call=lambda action, **data: history.dispatch(manager, reader, action, data))


def test_local_group_and_portable_report_roundtrip(env):
    before = env.manager.platform_path.read_bytes()
    r = env.call('local', filename='Player.log')
    card = r['issues'][0]
    assert card['target_line'] == 1
    assert card['mods'][0]['package_id'] == 'example.source'
    assert card['confidence'] == 'suspected' and card['trial'] == ['example.source']
    assert [i['target_line'] for i in card['children']] == [3,4]
    assert {i['target_line'] for i in r['issues']} == {1,5,6,7}
    assert r['issues'][-1]['level'] == 'WARNING'
    call = next(i for i in r['issues'] if i['target_line']==7)
    assert call['confidence']=='related' and call['trial']==[]
    assert call['ref']=='AABBCCDD'
    assert r['totals']['groups']==6 and r['totals']['omitted']==0
    doc = env.call('export', id=r['id'])
    assert doc['format']==FORMAT and doc['log_sha256']==hashlib.sha256(env.path.read_bytes()).hexdigest()
    assert str(env.path.parent) not in json.dumps(doc,ensure_ascii=False)
    doc['issues'][0].update(title='Agent 提示', reason='建议先单独试跑')
    imported = env.call('import', text=json.dumps(doc))
    assert imported['source']=='agent' and imported['issues'][0]['title']=='Agent 提示'
    assert len(imported['issues'][0]['children'])==2
    assert len(env.call('index')['history'])==2
    assert env.manager.platform_path.read_bytes()==before


def test_unknown_and_unsupported_never_get_a_real_action(env):
    doc = dict(format=FORMAT, filename='Player.log', issues=[
        dict(target_line=7, ref='AABBCCDD', title='Agent', reason='suspect', confidence='confirmed',
             cause='order', moves=[dict(package_id='example.source',after=CORE)],
             mods=[dict(package_id=CORE,role='suspect'), dict(package_id='ghost.nobody',name='SkyAddon')])])
    r = env.call('import', text=json.dumps(doc))
    item = r['issues'][0]
    assert item['cause']=='unknown' and item['confidence']=='related' and not item['moves']
    assert not item['trial']
    assert {m['package_id'] for m in item['mods'] if not m.get('unresolved')}=={'example.source'}
    assert [m['name'] for m in item['mods'] if m.get('unresolved')]==[CORE,'SkyAddon']
    assert env.call('assistant', filename='Player.log', issues=[dict(target_line=7, ref='AABBCCDD', mods=[])])['source']=='assistant'
    for update in [dict(target_line=999),dict(ref='AAAABBBB'),dict(ref='',evidence='different game')]:
        broken = dict(doc, issues=[dict(doc['issues'][0],**update)])
        with pytest.raises(ValueError):
            env.call('import',text=json.dumps(broken))
    for update in [dict(profile='another'),dict(filename='../Player.log'),dict(log_sha256='a'*64)]:
        with pytest.raises(ValueError):
            env.call('import',text=json.dumps(dict(doc, **update)))


@pytest.mark.parametrize('raw', ['null','{}','[]','x'*2100000,'['*3000, '{"format":"other"}'], ids=['null','empty','array','large','deep','other'])
def test_untrusted_data(raw):
    with pytest.raises(ValueError):
        parse_document(raw)


def test_order_needs_inversion_and_conflict_is_only_a_confirmed_rule():
    row = dict(target_line=4, level='ERROR', message_preview='failure',
               matched_mods=[dict(package_id='first'), dict(package_id='second')])
    edge = dict(package_id='first',after='second')
    hint = dict(cause='order',moves=[edge], target_line=4)
    def item(base):
        return make_cards([dict(row,order_rules=[edge])],[hint],base)[0]
    assert not item(['second','first'])['moves']
    assert item(['first','second'])['moves']==[edge]
    conflict=make_cards([dict(row,conflict_mods=['first','second'])],[],['first','second'])[0]
    assert conflict['cause']=='conflict' and conflict['confidence']=='confirmed'
    assert len(conflict['trial'])==1
    assert make_cards([dict(row,conflict_mods=['first','second'])],[],['first'])[0]['cause']!='conflict'


def test_trial_provenance_and_verification_survive_rotation(env, tmp_path):
    before = env.manager.platform_path.read_bytes()
    report = env.call('local', filename='Player.log')
    rid = report['id']
    with pytest.raises(ValueError):
        env.call('trial', id=rid, base=ORIGINAL, ids=ORIGINAL[1:])  # not a suspect
    draft = env.call('trial', id=rid, base=ORIGINAL, ids=ORIGINAL[:-1])
    assert draft['report_id']==rid and draft['ids']==ORIGINAL[:-1]
    with pytest.raises(ValueError):
        env.call('trial', id=rid, base=ORIGINAL, ids=ORIGINAL[:-1])  # no silent overwrite
    assert env.manager.platform_path.read_bytes() == before
    env.path.unlink()
    assert env.call('read',id=rid)['issues'][0]['evidence']
    request = dict(profile='default',token=draft['token'])
    ids = trial_lab.trial_ids(env.manager,request)
    trial_lab.start(env.manager,env.assets,ids,token=draft['token'])
    latest = tmp_path/'second.log'
    latest.write_text(HEAD+'brand new failure\n2026-12-22 12:33:02 WARN [Verse] unrelated texture\n',encoding='utf8')
    _capture(Path(env.ctx.backup_dir)/'game-log-history',latest,'Player.log',[])
    trial_lab.finish(env.ctx)
    saved = env.call('read',id=rid)
    assert len(saved['checks'])==1
    result = saved['checks'][0]
    assert result['counts']['new']==1 and result['counts']['persistent']==1 and result['counts']['gone']>=1
    assert result['removed']==['example.source_steam']
    assert result['outcomes']['1']['status']=='gone'
    assert result['outcomes']['6']['status']=='persistent'
    assert result['new_items'][0]['message']=='brand new failure'
    assert saved['actions'][0]['kind']=='trial' and saved['actions'][0]['ids']==['example.source_steam']
    assert env.manager.platform_path.read_bytes()==before
    trial_lab.finish(env.ctx)
    assert len(env.call('read',id=rid)['checks'])==1
    trial_lab.edit(env.manager,'verdict',dict(id=result['run'],value='passed'))
    assert env.call('read',id=rid)['checks'][0]['verdict']=='passed'


def test_rotation_and_unrelated_run_never_rewrite_report(env,tmp_path):
    report = env.call('local', filename='Player.log')
    rid = report['id']
    assert env.call('context', id=rid, line=7)['line']==8
    env.path.write_text(HEAD+'swapped launch\n',encoding='utf8')
    with pytest.raises(ValueError):
        env.call('context',id=rid,line=1)
    trial_lab.start(env.manager,env.assets,None)
    _capture(Path(env.ctx.backup_dir)/'game-log-history',env.path,'Player.log',[])
    trial_lab.finish(env.ctx)
    assert env.call('read',id=rid)['checks']==[]
    env.call('record',id=rid,kind='disable',ids=['example.source_steam'])
    with pytest.raises(ValueError):
        env.call('record',id=rid,kind='execute',ids=['unknown.id'])
    assert env.call('read',id=rid)['actions'][0]['kind']=='disable'


def test_duplicate_and_missing_identity_are_not_clickable(env):
    env.assets[0]['has_package_conflict']=True
    r=env.call('local',filename='Player.log')
    assert all('example.source' not in item['trial'] for item in r['issues'])
    assert all(m.get('package_id')!='example.source' for item in r['issues'] for m in item['mods'])


def test_explicit_next_launch_tracking_and_invalid_record(env):
    rid=env.call('local',filename='Player.log')['id']
    env.call('track',id=rid)
    assert env.call('read',id=rid)['tracking']
    trial_lab.start(env.manager,env.assets)
    env.path.write_text(HEAD+'other thing\n',encoding='utf8')
    _capture(Path(env.ctx.backup_dir)/'game-log-history',env.path,'Player.log',[])
    trial_lab.finish(env.ctx)
    r=env.call('read',id=rid)
    assert not r['tracking'] and len(r['checks'])==1
    assert r['checks'][0]['counts']['new']==1
    with pytest.raises(ValueError):
        env.call('read',id='../not-here')


def test_unique_dependency_namespace_and_ref_retained_in_realistic_noise(env):
    text = HEAD + BODY.replace("SkyAddon.Talent\n", "Magic.Talent\n")
    text += ''.join(HEAD+f"unrelated issue {chr(1000+n)}\n" for n in range(200))
    text += (HEAD+"NullReferenceException\n[Ref AA123456]\n    at Verse.KeyBindingDef.get_JustPressed()\n")*5
    env.path.write_text(text,encoding="utf8")
    report = env.call("local",filename="Player.log")
    assert [child['target_line'] for child in report['issues'][0]['children']]==[3,4]
    assert next(i for i in report['issues'] if i['ref']=='AA123456')['repeat_count']==5
    assert report['totals']['omitted']>0


def test_shared_namespace_never_becomes_a_unique_cascade():
    info = dict(consumer='Addon',dependencies=['Magic'],examples=['Magic.Foo'],type_count=1)
    rows = [dict(target_line=i,level='ERROR',message_preview='failed',assemblies=dict(info,consumer=str(i))) for i in [1,2]]
    rows.append(dict(target_line=3,level='ERROR',message_preview='Could not find type named Magic.Other'))
    assert len(make_cards(rows,[],[]))==3


def test_agent_output_dialog_reimport_and_history_fallback(env, tmp_path, monkeypatch):
    from backend.managers.mgr_files import FileManager
    from backend.managers.game_log_archive import history_files
    rid = env.call('local', filename='Player.log')['id']
    target = tmp_path/'transfer.json'
    monkeypatch.setattr(FileManager, 'save_file_dialog', lambda **kw: str(target))
    assert env.call('save',id=rid)['saved']
    with pytest.raises(ValueError):
        env.call('save', id=rid)
    _capture(Path(env.ctx.backup_dir)/'game-log-history',env.path,'Player.log',[])
    env.path.write_text(HEAD+'other session',encoding='utf8')
    monkeypatch.setattr(env.reader,'get_log_files',lambda: [dict(name='Player.log',path=str(env.path))]+history_files(env.ctx))
    r=env.call('import',text=target.read_text('utf8'))
    assert r['filename'].startswith('History_')
    assert r['issues'][0]['trial']==['example.source']


def test_api_boundary(env):
    from backend.api import API
    api=API.__new__(API)
    api.active_context=env.ctx
    api.load_order_mgr=env.manager
    api.game_log_mgr=env.reader
    assert api.diagnosis_reports('other','index')['status']=='error'
    assert api.diagnosis_reports('default','import',dict(text='{}'))['status']!='success'
    result=api.diagnosis_reports('default','local',dict(filename='Player.log'))
    assert result['status']=='success'
    assert api.diagnosis_reports('default','index')['data']['history'][0]['id']==result['data']['id']


def test_no_false_resolution_when_companion_log_is_broken(env,tmp_path,monkeypatch):
    p=tmp_path/'RimCrow_Realtime.log'
    p.write_text(json.dumps(dict(message='failure',level='ERROR',details='at SkyAddon.Test.Crash()',count=6,
                                 context=dict(relatedModIds=['example.source'])))+'\n',encoding='utf8')
    monkeypatch.setattr(env.reader,'get_log_files',lambda:[dict(name=p.name,path=str(p))])
    r=env.call('local',filename=p.name)
    assert r['issues'][0]['repeat_count']==6
    env.call('track',id=r['id'])
    trial_lab.start(env.manager,env.assets)
    p.write_text('{"corrupt":',encoding='utf8')
    _capture(Path(env.ctx.backup_dir)/'game-log-history',p,p.name,[])
    trial_lab.finish(env.ctx)
    prior=env.call('read',id=r['id'])
    assert not prior['checks'] and not prior['tracking']
    assert prior['actions'][0]['kind']=='unavailable'


def test_repeat_with_message_variations_preserves_individual_context(env):
    env.path.write_text(HEAD+'Exception first\n[Ref AABBCCDD]\n at Alpha.Draw()\n'+
                        HEAD+'Exception second\n[Ref AABBCCDD]\n at Alpha.Draw()\n',encoding='utf8')
    r=env.call('local',filename='Player.log')
    assert len({c['key'] for c in r['issues']})==2
    assert env.call('context',id=r['id'],line=4)['line'] in (4,5)


def test_ai_and_agent_can_focus_on_single_repeated_symptom(env):
    env.path.write_text(HEAD+'Exception ticking\n[Ref ABCDEF12]\n at SkyAddon.Draw()\n'+
                        HEAD+'Exception ticking\n[Ref ABCDEF12] Duplicate stacktrace\n',encoding='utf8')
    r=env.call('assistant',filename='Player.log',issues=[
        dict(target_line=4,ref='ABCDEF12',evidence='Exception ticking',title='重复症状')])
    assert r['issues'][0]['title']=='重复症状' and r['issues'][0]['target_line']==1
    assert r['issues'][0]['repeat_count']==2


def test_import_incomplete_mod_and_disabled_source_are_not_activated(env):
    doc = dict(format=FORMAT, filename='Player.log', issues=[
        dict(target_line=7,evidence='Exception ticking',title='Agent',reason='调用者',
             mods=[dict(name='SkyAddon',role='suspect')])])
    r = env.call('import',text=json.dumps(doc))
    assert len(r['issues'][0]['mods'])==1  # unique AND already located from local stack
    assert r['issues'][0]['mods'][0]['package_id']=='example.source'


def test_corrected_historical_inversion_never_suggests_stopping_the_mod():
    row=dict(target_line=10152,level='ERROR',message_preview='missing parent',def_evidence=dict(
        def_name='HKJ_ControlDoor',parent='DoorBase', definition=dict(package_id='tech',name='黑科技',
        parent_in_core=True,position=11,core_position=17)))
    card=make_cards([row],[],[CORE,'tech'])[0]
    assert card['basis']=='corrected' and not card['trial'] and not card['moves']
    assert '11' in card['reason'] and '17' in card['reason']
    assert not any(m['role']=='suspect' for m in card['mods'])
    issue=make_cards([row],[],['tech',CORE])[0]
    assert issue['cause']=='order' and issue['moves']==[dict(package_id='tech',after=CORE)]


def test_external_agent_can_cite_nested_typeload_line(env):
    doc = dict(format=FORMAT,filename='Player.log',issues=[
        dict(target_line=2,evidence="Could not load type 'Magic.Spell'",title='程序集无法加载',
             reason='主体引用了前置中缺失的类型。')])
    r=env.call('import',text=json.dumps(doc))
    c=r['issues'][0]
    assert c['target_line']==1 and c['cited_line']==2 and c['title']=='程序集无法加载'
    assert c['assessment']=='主体引用了前置中缺失的类型。'
    doc['issues'][0]['evidence']='wrong stack frame'
    with pytest.raises(ValueError):
        env.call('import',text=json.dumps(doc))
