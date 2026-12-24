"""Falsifiable, local evidence for two distinct startup failures in one game session."""
from pathlib import Path
from types import SimpleNamespace
import hashlib
import json
import os
import shutil
import time
import zipfile

import pytest

from tests.test_platform_order import context, ORIGINAL
from tests.test_diagnosis_reports import env
from backend.ai.log_issue_cards import build_log_issues, wants_diagnosis
from backend.managers.mgr_game_logs import LogCondenser
from backend.managers.game_log_archive import _capture, history_files


SUMMARY = """The game hit an unknown fatal error.

This crash was quite likely caused by these mods: Pixel Helper, Loading Progress.

Exception 0xc0000005
   at pixels_native.dll+0x70112
   at ILStubClass.IL_STUB_PInvoke [0x00000]
   at SkyAddon.Textures.Load [0x00007]
   at Verse.Content.Load [0x00001]
   at Magic.Loader.Update [0x00012]
   at Verse.Root.Update [0x00022]
   at coreclr.dll!CallDescrWorkerInternal+0x83
private: C:/Users/demo/secret.txt
"""
STAMP = '2026-12-23 16:04:42.939 '
RESET = """WARN [Verse] Caught exception while loading play data but there are active mods other than Core. Resetting mods config and trying again.
The exception was: System.NullReferenceException: Object reference not set to an instance of an object.
[Ref 87865D71]
   at RimWorld.RecipeDefGenerator.SetIngredients(ThingDef def) in Assembly-CSharp.dll:token 0x1
   at RimWorld.RecipeDefGenerator.FromMaker() in Assembly-CSharp.dll:token 0x2
   at RimWorld.RecipeDefGenerator.FromMore() in Assembly-CSharp.dll:token 0x3
   at RimWorld.RecipeDefGenerator.Create() in Assembly-CSharp.dll:token 0x4
   at System.Linq.Enumerable.MoveNext() in System.Linq.dll:token 0x5
   at MU.Patch_AddCountWorker.Postfix() in SkyAddon.dll:token 0x6
    - POSTFIX mod.stranger: Helper <- Void Other.Fake:Postfix()
2026-12-23 16:04:51.136 WARN [Verse] Could not recover from errors loading play data. Giving up.
2026-12-23 16:04:51.137 ERROR [Verse] Exception from asynchronous event: System.NullReferenceException
[Ref C86B4C28]
   at Another.Settings.Apply() in Magic.dll:token 0xa
"""
def crash(env, body=None, summary=SUMMARY):
    folder = Path(env.ctx.user_data_path)/'Crashes'
    folder.mkdir(exist_ok=True)
    path = folder/'2026-12-23_16-04-51.zip'
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('Player.log', env.path.read_bytes() if body is None else body)
        z.writestr('summary.txt', summary)
        z.writestr('system.txt', 'NEVER_SEND_MACHINE_DETAILS')
        z.writestr('crash.dmp', b'NEVER_SEND_DUMP')
    return path


def facts(env, selected=None, budget=3000):
    return LogCondenser.read_for_ai(env.reader, str(env.path), budget, selected)[1]['errors']


def ai_cards(rows, hints=()):
    attachment = SimpleNamespace(type='diagnosis_context', facts=dict(source_type='game', errors=rows))
    return build_log_issues([attachment], list(hints))


def test_exact_session_crash_beats_reset_and_survives_ai_omission(env):
    before = env.manager.platform_path.read_bytes()
    env.path.write_text(STAMP+RESET, encoding='utf8')
    (Path(env.assets[0]['path'])/'pixels_native.dll').touch()
    crash(env)
    rows = facts(env)
    row = rows[0]
    assert row['event']=='fatal_exit' and row['target_line']==0
    assert row['crash']['module']=='pixels_native.dll'
    assert row['crash']['code']=='0xC0000005'
    assert row['crash_owner']=='example.source'
    assert {m['package_id'] for m in row['matched_mods']}=={'example.source','example.magic'}
    assert not any(s in str(rows) for s in ['secret.txt','NEVER_SEND',str(env.path.parent)])
    for hints in [[], [dict(target_line=0, cause='conflict', reason='pretend', mods=[
            dict(package_id='example.magic',role='suspect',recommendation='pause',why='bad'),
            dict(package_id='example.source',role='suspect',recommendation='pause',why='复测加载')])]]:
        cards = ai_cards(rows, hints)
        report = env.call('assistant', filename='Player.log', issues=cards)
        fatal = report['issues'][0]
        assert fatal['event']=='fatal_exit' and fatal['basis']=='native_crash'
        assert fatal['trial']==['example.source'] and not fatal['moves']
        graph = report['graph']
        assert graph['problems'][0]['effect']=='fatal_exit'
        assert graph['plan']['tokens']==['example.source_steam']
        assert graph['mods'][0]['score']==90
        if hints:
            assert graph['mods'][0]['advice']=='pause'
        assert graph['mods'][1]['advice']!='pause'
        assert env.call('read',id=report['id'])['graph']==graph
        doc = env.call('export',id=report['id'])
        assert env.call('import',text=json.dumps(doc))['issues'][0]['basis']=='native_crash'
    assert before==env.manager.platform_path.read_bytes()


def test_no_error_in_player_log_still_diagnoses_matching_crash(env):
    env.path.write_text(STAMP+'INFO [Verse] Starting\n',encoding='utf8')
    crash(env)
    assert facts(env)[0]['event']=='fatal_exit'
    r = env.call('local',filename='Player.log')
    assert r['graph']['plan']['tokens']==[]
    assert r['issues'][0]['confidence']!='confirmed'
    assert r['graph']['problems'][0]['impact']==100


def test_zip_arrives_after_preflight_no_unrelated_or_stale_crash(env):
    env.path.write_text(STAMP+'ERROR [Verse] unrelated\n'+STAMP+RESET,encoding='utf8')
    (Path(env.assets[0]['path'])/'pixels_native.dll').touch()
    def fatal(rows):
        return any(r.get('event')=='fatal_exit' for r in rows)
    assert not fatal(facts(env))
    assert not fatal(env.call('local',filename='Player.log')['issues'])
    crash(env, env.path.read_bytes().replace(b'unrelated',b'otherwise'))
    assert not fatal(facts(env))
    z = crash(env)
    assert fatal(facts(env))
    assert fatal(env.call('local',filename='Player.log')['issues'])
    assert not fatal(facts(env,[1]))
    assert fatal(facts(env,[2]))
    forged = ai_cards(facts(env))
    z.write_bytes(b'not a zip')
    assert not fatal(facts(env))
    with pytest.raises(ValueError):
        env.call('assistant', filename='Player.log', issues=forged)
    crash(env, summary='private text with no crash')
    assert not fatal(facts(env))


def test_verified_frames_only_and_failed_recovery_not_in_progress(env):
    env.path.write_text(STAMP+RESET, encoding='utf8')
    rows = facts(env)
    reset = next(r for r in rows if r.get('event')=='mods_reset')
    assert 'SkyAddon.dll' in str(reset) and 'mod.stranger' not in str(reset)
    assert [m['package_id'] for m in reset['matched_mods']]==['example.source']
    assert reset['recovery_failed_line']==11
    hints = [dict(target_line=1, reason='guess', mods=[
        dict(package_id='example.source', role='suspect', recommendation='pause',why='bad')])]
    r = env.call('assistant',filename='Player.log',issues=ai_cards(rows,hints))
    g = r['graph']
    assert g['plan']['tokens']==[]
    assert {m['pid'] for m in g['mods']}=={'example.source','example.magic'}
    assert all(m['advice']!='pause' for m in g['mods'])
    first = next(p for p in g['problems'] if p['line']==1)
    assert first['effect']=='recovery_failed' and first['impact']==100
    assert 12 in first['related']
    assert 'SkyAddon.dll' in next(i for i in r['issues'] if i['target_line']==1)['stack']
    assert any(p['line']==12 and p['ref']=='C86B4C28' for p in g['problems'])


def test_unconfirmed_crash_frame_never_enables_bulk_disabling(env):
    env.path.write_text(STAMP+RESET, encoding='utf8')
    for mod in env.assets:
        (Path(mod['path'])/'pixels_native.dll').touch()
    crash(env)
    r = env.call('local',filename='Player.log')
    assert r['issues'][0]['event']=='fatal_exit' and not r['graph']['plan']['tokens']
    assert all(m['score'] is None or m['score']<=20 for m in r['graph']['mods'])
    (Path(env.assets[0]['path'])/'pixels_native.dll').unlink()
    assert not env.call('local',filename='Player.log')['graph']['plan']['tokens']


def test_archived_crash_verified_by_log_content_not_nearest_date(env):
    env.path.write_text(STAMP+RESET, encoding='utf8')
    crash(env)
    _capture(Path(env.ctx.backup_dir)/'game-log-history',env.path,'Player.log',[])
    old = history_files(env.ctx)
    env.reader.get_log_files = lambda: [dict(name='Player.log',path=str(env.path)),*old]
    cards = ai_cards(facts(env))
    env.path.write_text(STAMP+'INFO [Verse] different session\n',encoding='utf8')
    archived = env.call('assistant',filename='Player.log',issues=cards)
    assert archived['filename']==old[0]['name']
    assert archived['issues'][0]['event']=='fatal_exit'
    assert all(r.get('event')!='fatal_exit' for r in facts(env))


def test_stopped_while_loading_is_diagnostic_but_normal_exit_is_not():
    assert wants_diagnosis('游戏启动时直接停止运行了，哪个 mod 有问题')
    assert wants_diagnosis('加载完自己退了')
    assert not wants_diagnosis('游戏已经退出，怎么查看版本？')
    assert not wants_diagnosis('解释一下停止运行这个词')


@pytest.mark.parametrize('question', ['那下一个呢', '还是不行', '先关哪一个', '还有哪些要停', '继续', '停了还是这样', '那 Kure 呢？'])
def test_short_continuations_only_with_an_actual_previous_report(question):
    assert wants_diagnosis(question, {'followup':True, 'previous_names':['Kure']})


@pytest.mark.parametrize('question', ['你好','哪个是性能优化器？','解释一下这句','翻译成中文','怎么导入列表','为什么叫地图？','哪些 DLC 值得买','这个游戏多少钱','那怎么设置代理','我没想排查，只要介绍'])
def test_lookup_after_diagnosis_remains_ordinary_chat(question):
    assert not wants_diagnosis(question, {'followup':True})


def recipe_fixture(env, extra=''):
    child, parent = env.assets
    child['dependencies_mods']=[dict(package_id=parent['package_id'],version_requirement=['1.6'])]
    for mod, folder, content in [
        (child,'Common/Defs','<ThingDef ParentName="Scroll"><defName>Book_A</defName><recipeMaker/></ThingDef>'),
        (parent,'v1.6/Defs','<ThingDef Name="Scroll" Abstract="True"/>')]:
        root = Path(mod['path'])/folder
        root.mkdir(parents=True,exist_ok=True)
        (root/'items.xml').write_text('<Defs>'+content+'</Defs>',encoding='utf8')
    env.path.write_text(STAMP+'ERROR [Verse] XML error: Could not find parent node named "Scroll" for node "ThingDef". Full node: <ThingDef ParentName="Scroll"><defName>Book_A</defName><recipeMaker/></ThingDef>\n'+
                        STAMP+RESET+extra,encoding='utf8')
    snapshot=Path(env.ctx.backup_dir)/'Latest_ModList.rml'
    snapshot.write_text('<savedModList><meta><gameVersion>1.7</gameVersion></meta><modList><ids>'+
                        ''.join('<li>'+x+'</li>' for x in ORIGINAL)+'</ids></modList></savedModList>',encoding='utf8')
    t=time.mktime((2026,12,23,16,4,22,0,0,-1))
    os.utime(snapshot,(t,t))
    return snapshot


def test_recipe_node_can_wrap_after_the_label(env):
    recipe_fixture(env)
    env.path.write_text(env.path.read_text('utf8').replace('<recipeMaker/>','<description>First line\nSecond line</description><recipeMaker/>'),encoding='utf8')
    graph = env.call('local',filename='Player.log')['graph']
    assert graph['plan']['tokens']==['example.source_steam']


def test_identical_preflight_and_report_share_one_parse(env,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    recipe_fixture(env)
    go = Barrier(2)
    original=env.reader._parse_file_to_blocks
    calls=[]
    def parse(*args,**kwargs):
        calls.append(1)
        time.sleep(.08)
        return original(*args,**kwargs)
    monkeypatch.setattr(env.reader,'_parse_file_to_blocks',parse)
    def report():
        go.wait(timeout=3)
        return LogCondenser.report_groups(env.reader,str(env.path))
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(report) for _ in range(2)]
        assert all(f.result(timeout=5)['errors'] for f in futures)
    assert len(calls)==1
    env.path.write_text(STAMP+RESET,encoding='utf8')
    assert LogCondenser.report_groups(env.reader,str(env.path))['errors']
    assert len(calls)==2


def test_recipe_owner_and_inactive_parent_must_be_locally_corroborated(env):
    snap = recipe_fixture(env)
    rows = facts(env)
    candidate = next(r for r in rows if r.get('event')=='recipe_parent')
    assert candidate['target_line']==1 and candidate['recipe']['reset_line']==2
    assert candidate['recipe']['provider']['package_id']=='example.magic'
    assert candidate['recipe']['owner']['package_id']=='example.source'
    r=env.call('assistant',filename='Player.log',issues=ai_cards(rows))
    assert r['graph']['plan']['tokens']==['example.source_steam']
    m=r['graph']['mods'][0]
    assert m['score']==60 and m['via']==2
    assert 2 in next(p for p in r['graph']['problems'] if p['line']==1)['related']
    assert env.call('local',filename='Player.log')['graph']['plan']['tokens']==['example.source_steam']
    snap.unlink()
    assert not any(row.get('recipe') for row in facts(env))


def test_without_matching_parent_definition_or_after_changing_list_no_recipe_removal(env):
    recipe_fixture(env)
    (Path(env.assets[1]['path'])/'v1.6/Defs/items.xml').write_text('<Defs/>',encoding='utf8')
    assert not any(r.get('recipe') for r in facts(env))
    assert not env.call('local',filename='Player.log')['graph']['plan']['tokens']


PATCH = """ERROR [Verse] [SkyAddon - Start of stack trace]
Verse.PatchOperationAdd(xpath="Defs/ThingDef[defName = 'DoesNotExist']"): Failed to find a node with the given xpath
[End of stack trace]
Source file: D:/private/folder/steamapps/workshop/content/294100/123456789/Common/Patches/absent.xml
"""


def test_secondary_patch_sources_visible_once_without_blame_or_paths(env):
    env.assets[0]['workshop_id']='123456789'
    noise = ''.join(STAMP+f'ERROR [Verse] Could not find a type named Example.Type_{chr(65+i%26)}{chr(65+i//26)}\n'
                    for i in range(100))
    env.path.write_text(noise+(STAMP+PATCH)*3+STAMP+RESET,encoding='utf8')
    rows=facts(env,budget=80000)
    patch=next(row for row in rows if row.get('event')=='patch_failure')
    assert patch['repeat_count']==3
    assert patch['matched_mods']==[{'package_id':'example.source','name':'SkyAddon'}]
    assert 'private/folder' not in str(patch)
    fake=dict(target_line=patch['target_line'],cause='other',mods=[
        dict(package_id='example.source',name='SkyAddon',role='suspect',recommendation='pause',why='停用')])
    cards=ai_cards(rows,[fake])
    for r in [env.call('assistant',filename='Player.log',issues=cards),env.call('local',filename='Player.log')]:
        p=next(i for i in r['issues'] if i['event']=='patch_failure')
        assert p['mods'][0]['role']=='related'
        assert not p['trial'] and not r['graph']['plan']['tokens']
        assert 'private/folder' not in str(p)
        assert len([m for m in r['graph']['mods'] if m['pid']=='example.source'])==1
        assert len([i for i in r['issues'] if 'Could not find a type named Example.' in i['evidence']])==1
        assert any(i['child_count']>50 for i in r['issues'])


def test_patch_header_with_inconsistent_source_id_is_unresolved(env):
    env.assets[0]['workshop_id']='333'
    env.assets[1]['workshop_id']='123456789'
    env.path.write_text(STAMP+PATCH,encoding='utf8')
    assert not facts(env)[0].get('matched_mods')
    assert not env.call('local',filename='Player.log')['graph']['mods']


@pytest.mark.parametrize('question',['失败是那个mod','失败是哪个 Mod','哪个模组引起的','这次闪退先关哪个'])
def test_cause_question_in_chinese(question):
    assert wants_diagnosis(question)


def test_suggestion_at_tail_of_summary_is_visible_and_verified(env):
    rows=[dict(target_line=i,level='ERROR',message_preview='unrelated',repeat_count=1) for i in range(1,140)]
    rows[-1]['matched_mods']=[dict(package_id='example.source',name='SkyAddon')]
    hints=[dict(target_line=139, title='复核第139行'),dict(target_line=1999,title='invented')]
    cards=ai_cards(rows,hints)
    assert len(cards)<=80
    assert 139 in {c['target_line'] for c in cards}
    assert 1999 not in {c['target_line'] for c in cards}


def test_post_reset_callers_show_as_secondary_only(env):
    env.path.write_text(STAMP+RESET+STAMP+'WARN [UnityDebug] null texture passed to GUI.DrawTexture\n'
                        '    at SkyAddon.Icons.Draw() in SkyAddon.dll:token 0x1\n',encoding='utf8')
    for r in [env.call('local',filename='Player.log'),
              env.call('assistant',filename='Player.log',issues=ai_cards(facts(env)))]:
        symptom=next(p for p in r['graph']['problems'] if p.get('event')=='after_reset')
        original=next(p for p in r['graph']['problems'] if p.get('event')=='mods_reset')
        assert symptom['line'] in original['related']
        assert symptom['line'] in next(m['lines'] for m in r['graph']['mods'] if m['pid']=='example.source')
        assert not r['graph']['plan']['tokens']


def test_repeated_draw_loop_keeps_startup_evidence_even_when_tail_fills_window(env):
    recipe_fixture(env)
    from backend.ai.player_incident import keep_evidence
    blocks=env.reader._parse_file_to_blocks(str(env.path),keep_all=True)
    for n in range(5000):
        blocks.append(dict(raw_lines=[n+1000], level='ERROR',message='draw',details=''))
    preserved=keep_evidence(blocks,2048)
    assert len(preserved)<=2048
    assert any('<recipeMaker' in b['message'] for b in preserved)
    assert any('Resetting mods' in b['message'] for b in preserved)
    assert preserved[-1]['raw_lines']==[5999]


def test_large_session_parses_once_across_assistant_and_archive(env,monkeypatch):
    from unittest.mock import patch
    (Path(env.assets[0]['path'])/'pixels_native.dll').touch()
    noise= ''.join(STAMP+'ERROR [Verse] Could not find a type named Missing.Type'+str(i)+'\n'+'    at Other.Type.Other('+'x'*1024+')\n' for i in range(2060))
    env.path.write_text(STAMP+RESET+noise,encoding='utf8')
    crash(env)
    with patch.object(env.reader,'_parse_file_to_blocks',wraps=env.reader._parse_file_to_blocks) as scans:
        rows=facts(env,budget=8000)
        assert rows[0]['crash_owner']=='example.source'
        count,data=LogCondenser.read_for_ai(env.reader,str(env.path),3000)
        assert count>2000 and data['group_count']>=len(data['errors'])
        r=env.call('assistant',filename='Player.log',issues=ai_cards(rows))
        assert r['graph']['mods'][0]['pid']=='example.source'
        assert scans.call_count==1
        env.path.write_text(STAMP+'ERROR [Verse] Another launch\n'+noise,encoding='utf8')
        assert not any(r.get('crash') for r in facts(env))
        assert scans.call_count==2


def test_menu_art_after_failed_retry_is_evidence_but_never_a_pause_target(env):
    recipe_fixture(env)
    textures=Path(env.assets[0]['path'])/'Textures/UI/HeroArt'
    textures.mkdir(parents=True)
    (textures/'MyMenu.png').write_bytes(b'image')
    lines=STAMP+"ERROR [Verse] Could not load Texture2D at 'UI/HeroArt/MyMenu' in any active mod or in base resources.\n    at RimWorld.UI_BackgroundMain.DoOverlay(Rect rect)\n"
    keys=STAMP+"ERROR [Verse] Root level exception in Update(): System.NullReferenceException\n    at Verse.KeyBindingDef.get_JustPressed()\n    at Verse.ScreenshotTaker.Update()\n"
    env.path.write_text(STAMP+RESET+(lines+keys)*51,encoding='utf8')
    rows=facts(env,budget=10000)
    menu=next(r for r in rows if r.get('symptom')=='menu_art')
    assert menu['repeat_count']==51 and menu['matched_mods'][0]['package_id']=='example.source'
    for r in [env.call('local',filename='Player.log'),env.call('assistant',filename='Player.log',issues=ai_cards(rows))]:
        assert not r['graph']['plan']['tokens']
        m=next(p for p in r['graph']['problems'] if p.get('symptom')=='menu_art')
        assert m['count']==51 and m['event']=='after_reset'
        assert r['graph']['repeated']=={'menu_art':51,'screenshot_key':51}
        assert any(m['line'] in v['lines'] for v in r['graph']['mods'] if v['pid']=='example.source')


def test_ambiguous_or_unsafe_menu_path_does_not_create_identity(env):
    from backend.ai.recipe_evidence import menu_art_owners
    for asset in env.assets:
        textures=Path(asset['path'])/'Textures/UI/HeroArt'
        textures.mkdir(parents=True)
        (textures/'Same.png').touch()
    ids=[m['package_id'] for m in env.assets]
    assert not menu_art_owners(env.ctx,ids,{'Same','../elsewhere','x:y','/absolute'})
