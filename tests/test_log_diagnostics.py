"""Unified report inputs. No model, network or installed game required."""
from types import SimpleNamespace

from backend.managers.mgr_game_logs import GameLogManager, LogCondenser
from backend.managers.log_delta import summarize


def test_waylith_wrapper_and_critical_are_actionable_but_engine_noise_is_not(tmp_path):
    log = tmp_path/'Player.log'
    log.write_text("""2026-12-21T12:00:01.733Z CRITICAL [Waylith] Exception in tick
[Ref ABCDEF12]
   at System.Environment.get_StackTrace()
   at MonoMod.Utils.DynamicMethodDefinition.Verse.Log.Error_Patch2(String s)
   at (wrapper dynamic-method) MonoMod.Utils.DynamicMethodDefinition.Flight.Plan.Land_Patch5()
   at Waylith.EngineApplication.RunFrame()
2026-12-21 12:00:05.100 WARN [Verse] [Loading Progress] null texture passed to GUI.DrawTexture
   at System.RuntimeMethodHandle.InvokeMethod()
   at InvokeStub_Flight.Plan.Draw(Object, Span)
2026-12-21 12:00:09 ERROR [Ref AABBCCDD] broken
""", encoding='utf8')
    reader = GameLogManager(SimpleNamespace(user_data_path=str(tmp_path)))
    records = reader.get_all_blocks(str(log), full_scan=True)
    rows = LogCondenser.condense_for_ai(records, stack_preview_lines=2)['errors']
    first = next(row for row in rows if row['target_line'] == 1)
    assert first['ref'] == 'ABCDEF12' and first['level'] == 'ERROR'
    assert first['message_preview'] == 'Exception in tick'
    assert 'Flight.Plan.Land' in first['stack_preview']
    assert all(junk not in first['stack_preview'] for junk in ('System.', 'Waylith.', 'MonoMod.', 'Verse.Log'))
    warn = next(row for row in rows if row['target_line'] == 7)
    assert warn['message_preview'].startswith('[Loading Progress]')
    assert 'Flight.Plan.Draw' in warn['stack_preview']
    assert any(row.get('ref') == 'AABBCCDD' for row in rows)
    groups, totals = summarize(log)
    assert totals == {'ERROR': 2, 'WARNING': 1}
    assert any('Flight.Plan.Land' in g['frame'] for g in groups.values())


def test_omissions_count_groups_and_occurrences_separately():
    blocks = [{'message': text, 'raw_lines':[n], 'count': n+2, 'level':'ERROR'}
              for n, text in enumerate(['Alpha','Beta','Beta','Gamma'],1)]
    data = LogCondenser.condense_for_ai(blocks, token_limit=160)
    assert data['group_count'] == 3 and data['selected_error_count'] == 1
    assert data['errors'][0]['repeat_count'] == 9
    assert data['omitted_group_count'] == 2
    assert data['omitted_repeat_count'] == 9
    assert data['total_repeat_count'] == 18 and '省略' in data['summary']


def test_identical_text_and_stack_but_different_refs_not_merged(tmp_path):
    log = tmp_path / 'Player.log'
    row = '2026-12-21 12:00:09 ERROR [Verse] tick error\n[Ref {}]\n at Flight.Plan.Move()\n'
    log.write_text(row.format('AABBCCDD') + row.format('AABBCDEE') + row.format('AABBCCDD'), encoding='utf8')
    groups, _ = summarize(log)
    assert sorted(g['count'] for g in groups.values()) == [1, 2]
