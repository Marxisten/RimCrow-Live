from types import SimpleNamespace
from unittest.mock import patch

from backend.ai.log_issue_cards import build_log_issues, enrich_issues
from backend.ai.def_output_contracts import build_assistant_output_contract
from backend.ai.assistant_runtime import AssistantRuntime
from backend.managers.mgr_game_logs import GameLogManager, LogCondenser


def attachment(rows):
    return [SimpleNamespace(type='diagnosis_context', facts=dict(source_type='game', errors=rows))]


def test_type_failure_deduplicates_mod_and_requires_verified_inversion(tmp_path):
    for name in ('Addon','0Lib','Lib'):
        root = tmp_path / ('addon' if name == 'Addon' else 'base') / 'Assemblies'
        root.mkdir(parents=True, exist_ok=True)
        (root / (name + '.dll')).touch()
    mods = [dict(name='Addon',package_id='a.addon',path=str(tmp_path / 'addon'),
                 dependencies_mods=[dict(package_id='b.base')]),
            dict(name='Base',package_id='b.base',path=str(tmp_path / 'base'))]
    for positions, expected in [({}, 'other'), ({'a.addon':9,'b.base':2},'other'),
                                ({'a.addon':3,'b.base':43},'order')]:
        row = dict(target_line=844, level='ERROR', event='assembly_types',
                   assemblies=dict(consumer='Addon',dependencies=['0Lib','Lib'],type_count=2))
        enrich_issues([row],mods,'1.7',positions=positions)
        requested = [dict(target_line=844,cause='order',moves=[dict(package_id='a.addon',after='b.base')])]
        card = build_log_issues(attachment([row]), requested)[0]
        assert [m['package_id'] for m in card['mods']] == ['a.addon','b.base']
        assert card['mods'][1]['role'] == 'dependency'
        assert card['cause'] == expected
        assert card['moves'] == (requested[0]['moves'] if expected == 'order' else [])


def test_raw_output_game_only():
    game = SimpleNamespace(id='assistant.log_game', action_types=[])
    app = SimpleNamespace(id='assistant.log_app', action_types=[])
    assert 'log_issues' in build_assistant_output_contract(game)
    assert 'log_issues' not in build_assistant_output_contract(app)
    runtime = object.__new__(AssistantRuntime)
    runtime.definition_manager = SimpleNamespace(action_definitions={})
    answer = '{"analysis":"test","actions":[],"log_issues":[{"target_line":1,"cause":"other"}]}'
    result = runtime._parse_final_text(answer, assistant=game)
    assert result['log_issues'][0]['target_line'] == 1
    assert not runtime._parse_final_text(answer, assistant=app).get('log_issues')


def test_ground_order_and_keep_unknowns_pending():
    row = dict(target_line=120, level="ERROR", message_preview="missing parent", def_evidence={
        'def_name':'Demo', 'parent':'DoorBase', 'definition':{'position':4,'package_id':'x.child',
        'name':'Mod X','core_position':6,'parent_in_core':True},
        'category_patch':{'package_id':'x.patch','name':'Patch X'}})
    unknown = dict(target_line=127, ref="AABBCCDD", level="WARNING", message_preview="Null")
    suggestions = [dict(target_line=128, cause='order'), dict(target_line=127, level='ERROR',
      mods=[dict(package_id='unknown.mod',role='conflict')],cause="order",
      moves=[dict(package_id='unknown.mod',after='x.child')])]
    cards = build_log_issues(attachment([row,unknown]), suggestions)
    assert [c['target_line'] for c in cards]==[120,127]
    assert cards[0]['moves']==[dict(package_id='x.child',after='ludeon.rimworld')]
    assert {m['role'] for m in cards[0]['mods']}=={'suspect','dependency','patch'}
    assert cards[1]['level']=='WARNING' and not cards[1]['mods'] and not cards[1]['moves']
    assert cards[1]['cause']=='unknown'
    assert build_log_issues([],suggestions)==[]


def test_conflicts_need_evidence_and_moves_are_scoped():
    rows = [dict(target_line=4, level='ERROR', message_preview='Mod a.test incompatible with b.test'),
            dict(target_line=8, level='WARNING', message_preview='[a.test] and [c.test]'),
            dict(target_line=11,level='ERROR',message_preview='[c.test] and [b.test]')]
    inventory = [dict(package_id='a.test', name='Mod A',load_after_mods=[{'package_id':'c.test'}]),
                 dict(package_id='b.test',name='Mod B'),dict(package_id='c.test',name='Mod C')]
    enrich_issues(rows,inventory,'1.7')
    suggestions=[dict(target_line=8,cause='order',reason='check',moves=[
        dict(package_id='a.test',after='c.test'),dict(package_id='b.test',after='c.test')]),
        dict(target_line=11,cause='conflict',mods=[dict(package_id='a.test',role='conflict')])]
    cards=sorted(build_log_issues(attachment(rows), suggestions), key=lambda row: row['target_line'])
    assert cards[0]['cause']=='conflict' and {m['role'] for m in cards[0]['mods']}=={'conflict'}
    assert cards[1]['moves']==[dict(package_id='a.test',after='c.test')]
    assert cards[2]['cause']=='unknown' and 'a.test' not in str(cards[2])
    assert not cards[0]['moves'] and not cards[2]['moves']


def test_summary_cache_does_not_bleed_between_selected_and_global_or_log_rewrites(tmp_path):
    path = tmp_path/'Player.log'
    path.write_text('Error one\nError two\n')
    manager = GameLogManager(SimpleNamespace(user_data_path=str(tmp_path)))
    with patch.object(manager, 'get_all_blocks', wraps=manager.get_all_blocks) as scan:
        for _ in range(2):
            n, data = LogCondenser.read_for_ai(manager, str(path), 2000)
            assert n == 2
            data['errors'].clear()
        assert scan.call_count == 1
        assert LogCondenser.read_for_ai(manager, str(path), 2000)[1]['errors']
        assert LogCondenser.read_for_ai(manager, str(path), 2000, [1])[0]==1
        path.write_text('Error second session\n')
        assert LogCondenser.read_for_ai(manager, str(path), 2000)[0]==1
        assert scan.call_count == 2
