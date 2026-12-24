"""One conversation, evidence-scoped graphs and reversible trial lists."""
import itertools
import json
import random
from types import SimpleNamespace

import pytest

from backend.ai.log_issue_cards import build_log_issues, enrich_issues, wants_diagnosis
from backend.ai.def_output_contracts import build_assistant_output_contract
from backend.ai.diagnosis_report import make_cards
from backend.ai.log_graph import build_graph, minimum_cover, classify_impact
from backend.managers import trial_lab
from tests.test_diagnosis_reports import env
from tests.test_platform_order import context, CORE, ORIGINAL


@pytest.mark.parametrize("question", [
    "你好", "这里的韩文是什么情况？", "翻译一下这段崩溃日志", "为什么叫地图？",
    "什么是 NullReferenceException？", "只解释这个红字是什么意思", "哪个是性能优化器？",
    "不用排查，只告诉我是什么模组", "上一条的分数怎么算？", "如何打开日志文件？",
    "What does this error mean?", "只用文字分析日志问题，不要图谱",
    "这段话翻成中文\n【引用日志 #29】地图加载失败",
    "怎么停用一个 Mod？","报错这个词用英语怎么说？","日志排查图谱怎么看？",
    "你上次排查的分数是怎么算的？","给我讲讲崩溃日志的格式","介绍一下游戏启动失败时的日志路径",
    "分析一下这个mod的简介，不用看报错","可以告知关停按钮在哪吗",
    "What is the difference between an error and a crash?",
])
def test_normal_chat_stays_text(question):
    assert not wants_diagnosis(question, {})


@pytest.mark.parametrize("question", [
    "分析日志问题", "请基于本次全局扫描结果直接开始排错，给出最可能的问题根因、证据和修复建议。",
    "请深度分析我提交的日志数据，并给出修复建议。", "进不去游戏怎么办", "怎么修复这条红字",
    "帮忙看下地图为什么加载失败", "哪个 Mod 导致这些异常？", "找出冲突的mod", "卡死了",
    "排查 #123 的根因", "这个报错是排序问题吗", "哪些模组建议先停用？", "Why does the game crash?",
    "Troubleshoot my save loading problem", "分析本次启动新增的错误",
    "帮我定位这个报错","这次我建不了地图","地图一直生成不出来","这个红字怎么关掉",
    "把它译成中文，然后看看哪个mod在报错","为什么我没法开新档？",
    "Which mods should I disable to fix this?", "Game failed to start",
])
def test_only_current_request_controls_diagnosis(question):
    assert wants_diagnosis(question, {})
    assert wants_diagnosis("arbitrary translated scan label", {"diagnose": True})
    assert not wants_diagnosis("好的", {"history": [{"content": question}]})


def test_model_advice_scoped_to_known_lines_and_mods():
    assistant = SimpleNamespace(id="assistant.log_game",action_types=[])
    assert 'recommendation' in build_assistant_output_contract(assistant)
    assert 'log_issues' not in build_assistant_output_contract(assistant, diagnostic=False)
    rows = [dict(target_line=3, level="ERROR", message_preview="Failure", matched_mods=[
        dict(name="Actual",package_id="demo.mod")])]
    att = [SimpleNamespace(type="diagnosis_context",facts={"source_type":"game","errors":rows})]
    hint = dict(target_line=3, reason="Check initialization", mods=[
        dict(package_id="demo.mod",role="suspect",recommendation="pause",why="A concrete reason",score=100),
        dict(package_id="fake.id",role="suspect",recommendation="pause",why="Wrong")])
    card = build_log_issues(att,[hint])[0]
    assert card['mods']==[dict(name="Actual",package_id="demo.mod",role="suspect",
                               recommendation="pause",why="A concrete reason")]
    assert not build_log_issues(att,[dict(hint,target_line=4)])[0]['mods'][0].get('recommendation')
    hint['mods'][0].update(recommendation=["pause"])
    assert not build_log_issues(att,[hint])[0]['mods'][0].get('recommendation')


@pytest.mark.parametrize('message,impact',[
    ('Could not load map for tile 253',100),('Error while loading a save',100),
    ('Cannot start game',100),('Crash!!!',100),('地图加载失败',100),
    ('Exception ticking Colonist',80),('Exception in Window.OnGUI',50),
    ('null texture passed to GUI.DrawTexture',10), ('NullReferenceException',None),
    ('A Mod named CrashLanding was loaded',None),('Map file found',None),
    ('Failed to load texture UI/Maps/Land',10),
])
def test_impact_from_observed_line_only(message,impact):
    assert classify_impact(dict(evidence=message))[0]==impact


def conflict(line,*mods,evidence='Could not load map'):
    return dict(target_line=line,level="ERROR",title=f"Error {line}",evidence=evidence,
                reason="test",basis="incompatibility",confidence="confirmed", cause="conflict",
                conflict_pairs=[list(mods)],mods=[dict(package_id=p,name=p,role="conflict") for p in mods],
                repeat_count=1,trial=[mods[-1]],children=[])


def graph(cards, ids=('a','b','c'), *, ignored=(), blocked=None):
    return build_graph(cards,[CORE,*ids],blocked=blocked or {},ignored=ignored)


def test_shared_node_across_errors_and_minimum_pair_choice():
    cards=[conflict(11,'a','b'),conflict(15,'a','c',evidence='null texture passed to GUI.DrawTexture')]
    cards[1]['repeat_count']=15773
    cards[0]['mods'][1].update(recommendation='pause',why='AI recommends B')
    result=graph(cards)
    mods={m['pid']:m for m in result['mods']}
    assert len(result['mods'])==3
    assert mods['a']['score']==90 and mods['c']['score']==9
    assert mods['a']['lines']==[11,15]
    assert result['plan']['tokens']==['a']
    assert result['plan']['covered']==[11,15] and result['plan']['exact']
    assert graph(cards,blocked={'a':'dependency'})['plan']['tokens']==['b','c']
    assert graph(cards,ignored=[('b','a')])['plan']['covered']==[15]
    assert graph(cards,ids=('a','b_steam','c'),blocked={'a':'dependency'})['plan']['tokens']==['b_steam','c']
    assert graph(cards,ids=('a','a_steam','b','c'))['plan']['tokens']==['b','c']


def test_pairwise_rules_do_not_imply_a_clique(tmp_path):
    ids=['test.a','test.b','test.c']
    rows=[dict(target_line=10,level='ERROR',message_preview='Could not load map',suspect_mods=ids)]
    assets=[dict(package_id=p,path=str(tmp_path),incompatible_mods=[dict(package_id=x) for x in
            (ids[1:] if p==ids[0] else [])]) for p in ids]
    enrich_issues(rows,assets,'1.7')
    cards=make_cards(rows,[],ids)
    assert cards[0]['conflict_pairs']==[ids[:2],[ids[0],ids[2]]]
    assert graph(cards,ids=ids)['plan']['tokens']==['test.a']
    assert graph(cards,ids=ids,blocked={'test.a':'linked'})['plan']['tokens']==ids[1:]
    # The third party can be disabled without invalidating the first pair.
    current=make_cards(rows,[],ids[:2])
    assert current[0]['conflict_pairs']==[ids[:2]]
    assert graph(current,ids=ids[:2])['plan']['tokens']==['test.a']


def test_annotations_cannot_turn_stack_patch_or_order_into_removal():
    base=['test.a','test.b']
    rows=[dict(target_line=8,level='ERROR',message_preview='Cannot start game',
               matched_mods=[dict(name=p,package_id=p) for p in base])]
    hints=[dict(target_line=8,reason='Maybe',mods=[dict(package_id=p,role='suspect',
              recommendation='pause',why='AI alone is insufficient') for p in base])]
    result=build_graph(make_cards(rows,hints,base),base,ai=True)
    assert not result['plan']['tokens']
    assert all(m['score']==20 for m in result['mods'])
    assert not any(m['why']=='AI alone is insufficient' for m in result['mods'])
    assert not any(link['why']=='AI alone is insufficient' for m in result['mods'] for link in m['links'])
    card=conflict(12,*base)
    card.update(cause='order',basis='order',trial=[],moves=[dict(package_id='test.a',after='test.b')])
    assert not graph([card],ids=base)['plan']['tokens']


def test_repeated_child_does_not_inflate_score_or_claim_reset_as_cause():
    card=conflict(1,'a','b',evidence='null texture passed to GUI.DrawTexture')
    card.update(event='mods_reset',child_count=301,child_repeats=16000,
                children=[dict(target_line=9,level='ERROR',evidence='Could not load map',repeat_count=16000)])
    data=graph([card])
    assert data['problems'][0]['child_count']==301
    assert all(m['score']!=100 for m in data['mods'])
    assert not data['plan']['tokens']


def test_minimum_cover_matches_exhaustive_for_small_crossing_networks():
    rng=random.Random(104)
    order=list('abcdefg')
    for _ in range(70):
        groups=[set(rng.sample(order,rng.randint(1,3))) for _ in range(rng.randint(1,12))]
        exact_min=next(k for k in range(len(order)+1)
                       if any(all(set(s)&g for g in groups) for s in itertools.combinations(order,k)))
        chosen, exact=minimum_cover(groups,order)
        assert exact and len(chosen)==exact_min and all(set(chosen)&g for g in groups)
    assert minimum_cover([{'a','b'}],['b','a'])[0]==['b']
    groups=[{str(i),str((i+1)%150)} for i in range(150)]
    chosen,exact=minimum_cover(groups,list(map(str,range(150))))
    assert not exact and all(set(chosen)&g for g in groups)


def test_graph_archive_preview_and_reversible_trial(env):
    hints=[dict(target_line=1, evidence='ReflectionTypeLoadException', mods=[
        dict(package_id='example.source',role='suspect',recommendation='pause',why='Failed to load SkyAddon'),
        dict(package_id='example.magic',role='dependency',recommendation='keep',why='Library only')])]
    report=env.call('assistant',filename='Player.log',issues=hints)
    assert report['graph']['plan']['tokens']==['example.source_steam']
    mod=next(m for m in report['graph']['mods'] if m['pid']=='example.source')
    assert mod['advice']=='pause' and mod['why']=='Failed to load SkyAddon'
    assert {c['line'] for c in report['graph']['problems'][0]['children']}=={3,4}
    before=env.manager.platform_path.read_bytes()
    data=dict(id=report['id'],base=ORIGINAL,ids=ORIGINAL[:-1])
    assert env.call('read',id=report['id'])['graph']==report['graph']
    with pytest.raises(ValueError):
        env.call('minimum_trial',**dict(data,ids=[CORE]))
    draft=env.call('minimum_trial',**data)
    assert draft['ids']==ORIGINAL[:-1] and draft['report_id']==report['id']
    with pytest.raises(ValueError):
        env.call('minimum_trial',**data)
    assert env.manager.platform_path.read_bytes()==before
    assert trial_lab.trial_ids(env.manager,dict(profile=env.ctx.profile_id,token=draft['token']))==ORIGINAL[:-1]
    env.assets[0]['disabled']=True
    with pytest.raises(ValueError):
        env.call('minimum_trial',**dict(data,previous=draft['token']))
    with pytest.raises(ValueError):
        trial_lab.trial_ids(env.manager,dict(profile=env.ctx.profile_id,token=draft['token']))
    assert env.manager.platform_path.read_bytes()==before


def test_stale_report_or_dependency_cannot_override_current_list(env):
    report=env.call('local',filename='Player.log')
    data=dict(id=report['id'],base=ORIGINAL,ids=ORIGINAL[:-1])
    env.assets.append(dict(package_id='other',path=str(env.path.parent),
        dependencies_mods=[dict(package_id='example.source',version_requirement=['all'])]))
    env.manager.save_active_mods(ORIGINAL+['other'])
    with pytest.raises(ValueError):
        env.call('minimum_trial',**data)
    fresh=env.call('local',filename='Player.log')
    assert not fresh['graph']['plan']['tokens']
    assert not trial_lab.edit(env.manager,'inspect',{})['draft']


def test_observer_and_affected_content_cannot_become_suspects(tmp_path):
    ids = ['ilyvion.loadingprogress', 'sample.action', 'sample.content']
    mods = [dict(package_id=p,name=n,path=str(tmp_path)) for p,n in
            zip(ids,['Loading Progress','Action','Other'])]
    row = dict(target_line=8, level='ERROR',
        message_preview="[Loading Progress] Could not execute post-long-event action Verse.BuildableDef.PostLoad "
        "from 'Action' (sample.action), working on content from 'Other' (sample.content). "
        "Loading Progress only runs this action on the game's behalf.")
    enrich_issues([row],mods,'1.7')
    hint = dict(target_line=8,reason='Check',mods=[dict(package_id=p,role='suspect',recommendation='pause',why='guess')
                                                for p in ids])
    card=make_cards([row],[hint],ids)[0]
    assert {m['package_id']:m['role'] for m in card['mods']}=={
        ids[0]:'observer',ids[1]:'related',ids[2]:'affected'}
    assert not card['trial']
    graph=build_graph([card],ids,ai=True)
    assert not graph['plan']['tokens']
    assert graph['problems'][0]['effect']=='feature'


def test_crash_above_drawing_noise_and_unknown_remains_unassigned():
    from backend.managers.diagnosis_history import _select
    rows=[dict(level='ERROR',target_line=i,message_preview='Missing icon '+str(i),repeat_count=500)
          for i in range(1,100)]
    rows.append(dict(level='ERROR',target_line=127,message_preview='Could not load map',repeat_count=1))
    assert any(row['target_line']==127 for row in _select(rows,[]))
    assert classify_impact(dict(evidence='Error while instantiating a mod of type X'))[0]==50
    assert classify_impact(dict(evidence='Failed to patch Thing.Method'))[0]==50
    assert classify_impact(dict(evidence='Exception ticking world pawn'))[0]==80
    assert classify_impact(dict(evidence='XML error: unknown attribute'))[0] is None


def test_one_typed_failure_in_concrete_assembly_can_be_tested_but_not_the_wrapper(tmp_path):
    for assembly in ('Small','Wrapper'):
        f=tmp_path/assembly/'Assemblies'
        f.mkdir(parents=True)
        (f/(assembly+'.dll')).touch()
    mods=[dict(package_id='a.'+k.lower(),name=k,path=str(tmp_path/k)) for k in ('Small','Wrapper')]
    base=[m['package_id'] for m in mods]
    row=dict(target_line=1,level='ERROR',message_preview='Error while instantiating a mod of type Small.Entry: Error',
             stack_preview='at Small.Entry..ctor()\nat Wrapper.Prefix()')
    enrich_issues([row],mods,'1.7')
    card=make_cards([row],[],base)[0]
    assert card['trial']==['a.small'] and card['basis']=='initialization'
    assert graph([card],ids=base)['plan']['tokens']==['a.small']
    other=dict(target_line=2,level='ERROR',message_preview='Exception ticking world pawn. MissingMethodException:',
               stack_preview=row['stack_preview'])
    enrich_issues([other],mods,'1.7')
    hint=dict(target_line=2,reason='Specific failing method',mods=[
        dict(package_id=p,role='suspect',recommendation='pause',why='First frame') for p in base])
    candidate=make_cards([other],[hint],base)[0]
    tested=build_graph([candidate],base,ai=True)
    assert tested['plan']['tokens']==['a.small'] and tested['mods'][0]['score']==48
    assert not graph(make_cards([other],[],base),ids=base)['plan']['tokens']


def test_separate_blocking_plan_avoids_unnecessary_cosmetic_changes():
    result=graph([conflict(8,'a','b'),conflict(20,'c','d',evidence='Missing icon UI/Food')],ids=('a','b','c','d'))
    assert len(result['plan']['tokens'])==2
    assert result['priority']['tokens']==['a']
    assert result['priority']['covered']==[8]
    assert result['priority']['deferred']==[20]


def test_shared_low_impact_branch_is_already_covered_in_a_short_trial():
    cards=[conflict(8,'a','b'),conflict(16,'a','e',evidence='Missing icon UI/Water'),
           conflict(20,'c','d',evidence='Missing icon UI/Food')]
    plan=graph(cards,ids=('a','b','c','d','e'))['priority']
    assert plan['tokens']==['a']
    assert plan['covered']==[8,16] and plan['deferred']==[20]
    assert plan['branches']==2 and plan['total']==2


def test_small_input_budget_keeps_a_single_blocker_before_drawing_noise():
    from backend.managers.mgr_game_logs import LogCondenser
    blocks=[dict(message='Missing icon UI/Start',level='ERROR',count=15773,raw_lines=[1]),
            dict(message='Could not generate map for tile 272',level='ERROR',count=1,raw_lines=[2])]
    data=LogCondenser.condense_for_ai(blocks,token_limit=160)
    assert data['errors'][0]['target_line']==2
    assert data['omitted_repeat_count']==15773
    blocks[0]['_selected']=True
    assert LogCondenser.condense_for_ai(blocks,token_limit=160)['errors'][0]['target_line']==1


def test_new_report_cannot_substitute_local_for_requested_workshop_copy(env):
    env.assets[0]['store']='local'
    env.assets[0]['source']='local'
    report=env.call('local',filename='Player.log')
    assert not report['graph']['plan']['tokens']
    assert next(m for m in report['graph']['mods'] if m['pid']=='example.source')['blocked']=='missing'


def test_new_local_instance_in_same_path_invalidates_trial(env):
    env.assets[0]['local_version_id']='v1'
    report=env.call('local',filename='Player.log')
    env.assets[0]['local_version_id']='v2'
    latest=env.call('read',id=report['id'])
    assert not latest['graph']['plan']['tokens']
    assert next(m for m in latest['graph']['mods'] if m['pid']=='example.source')['blocked']=='changed'


def test_quoted_error_in_translation_or_question_does_not_trigger_diagnosis():
    assert not wants_diagnosis('帮我把这个崩溃报错翻译成中文')
    assert not wants_diagnosis('红字和黄字的区别是什么')
    assert not wants_diagnosis('之前说的报错是什么意思？')
    assert wants_diagnosis('这个 mod 启动后没有反应怎么办')
    assert wants_diagnosis('请分析这些警告')
    assert wants_diagnosis('分析一下')
    assert wants_diagnosis('帮我看看这个异常')
    assert wants_diagnosis('这个失败原因是什么？')
    assert not wants_diagnosis('这个日志的文件路径在哪里')
