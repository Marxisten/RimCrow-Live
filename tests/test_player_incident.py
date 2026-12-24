"""Regression cases for the Player.log -> diagnostic attachment path."""
from types import SimpleNamespace

from backend.managers.mgr_game_logs import GameLogManager, LogCondenser


def read(tmp_path, text, selected=None):
    path = tmp_path / "Player.log"
    path.write_text(text, encoding="utf-8")
    reader = GameLogManager(SimpleNamespace(user_data_path=str(tmp_path)))
    return (reader.get_raw_logs_by_lines(str(path), selected) if selected else
            reader.get_all_blocks(str(path), full_scan=True))


def summary(blocks, tokens=4000):
    return LogCondenser.condense_for_ai(blocks, token_limit=tokens, stack_preview_lines=2)["errors"]


def test_ref_is_not_info_preserve_real_origin_time_and_line(tmp_path):
    h = "2026-12-21 23:27:52.084 ERROR [Verse] Root level exception in Update(): System.NullReferenceException"
    stack = "\n[Ref 3E71416D]\n   at Verse.KeyBindingDef.get_JustPressed()\n   at Verse.ScreenshotTaker.Update()\n    - POSTFIX some.patch: Verse.Root.Update\n    at Waylith.EngineApplication.RunFrame()\n"
    text = h + stack + h.replace("52.084", "59.500") + stack + h + "\n[Ref 3E71417D]\n   at Other.Mod.Update()\n"
    blocks = read(tmp_path, text)
    assert len(blocks) == 2
    rows = summary(blocks)
    assert len(rows) == 2
    first = rows[0]
    assert first['ref'] == '3E71416D' and first['repeat_count'] == 2
    assert first['target_line'] == 1 and first['time'].endswith('52.084')
    assert "KeyBindingDef" in first['stack_preview'] and "ScreenshotTaker" in first['stack_preview']
    assert not first["suspect_namespaces"] and not first["suspect_mods"]
    selected = read(tmp_path, text, [8])
    assert len(selected) == 1 and selected[0]["level"] == "ERROR"
    assert 1 in selected[0]["raw_lines"] and "get_JustPressed" in selected[0]["details"]


def test_loader_exception_groups_types_with_consumer_and_keeps_physical_selection(tmp_path):
    text = """2026-12-21 23:24:55.550 ERROR [Verse] ReflectionTypeLoadException getting types in assembly Addon: System.Reflection.ReflectionTypeLoadException
Could not load type 'Lib.One' from assembly '0Lib, Version=6.4.0.0, Culture=neutral'.
Could not load type 'Lib.Two' from assembly 'Lib, Version=1.0.0.0'.
   at System.Reflection.RuntimeModule.GetTypes()
System.TypeLoadException: Could not load type 'Lib.One' from assembly '0Lib, Version=6.4.0.0, Culture=neutral'.
2026-12-21 23:24:58.422 ERROR [Verse] ReflectionTypeLoadException getting types in assembly ShieldGen: failed
Could not load type 'Other.Shield' from assembly 'Other, Version=1.0.0.0'.
"""
    rows = summary(read(tmp_path, text))
    assert [r['target_line'] for r in rows] == [1, 6]
    assert rows[0]['assemblies'] == dict(consumer='Addon', dependencies=['0Lib', 'Lib'],
                                         type_count=2, examples=['Lib.One', 'Lib.Two'])
    assert rows[1]['assemblies']['consumer'] == 'ShieldGen'
    selected = summary(read(tmp_path, text, [5]))
    assert len(selected) == 1 and selected[0]['target_line'] == 1


def test_same_message_different_gui_calls(tmp_path):
    h = "2026-12-21 23:30:16.001  WARN [UnityDebug] null texture passed to GUI.DrawTexture\n"
    def trace(name):
        return h + "    at Verse.Widgets.ButtonImage()\n    at Verse.WidgetRow.ButtonIcon()\n    at " + name + ".Draw()\n"
    rows = summary(read(tmp_path, trace('Alpha.Button') + trace('Beta.Toolbar') + h + "    at Alpha.Button.Draw()\n"))
    assert [row['repeat_count'] for row in rows] == [2, 1]
    assert 'Alpha.Button' in rows[0]['stack_preview'] and 'Beta.Toolbar' in rows[1]['stack_preview']


def test_reset_chain_survives_flood_and_selection(tmp_path):
    text = """2026-12-21 23:26:41.185 ERROR [Verse] XML error: Could not find parent node named "DoorBase" for node "ThingDef". Full node: <ThingDef ParentName="DoorBase"><defName>DemoDoor</defName><designationCategory>Doors</designationCategory></ThingDef>
2026-12-21 23:27:09.312 ERROR [Verse] Tried creating build blueprint for thing that has no blueprint class assigned!
2026-12-21 23:27:09.313  WARN [Verse] Caught exception while loading play data but there are active mods other than Core. Resetting mods config and trying again.
The exception was: System.NullReferenceException: Object reference not set
[Ref E5A3C345]
   at RimWorld.ThingDefGenerator_Buildings.NewFrameDef_Thing(ThingDef def)
   at RimWorld.ThingDefGenerator_Buildings.ImpliedBlueprintAndFrameDefs()
2026-12-21 23:27:11.856  WARN [Verse] Could not recover from errors loading play data. Giving up.
2026-12-21 23:27:11.857 ERROR [Verse] Exception from asynchronous event: System.NullReferenceException
[Ref 897BF027]
   at Example.Settings.ApplySettingsNow()
"""
    flood = '2026-12-21 23:30:16.001 ERROR [Verse] Root level exception in Update(): System.NullReferenceException\n[Ref 3E71416D]\n    at Verse.KeyBindingDef.get_JustPressed()\n'
    text += flood * 50
    for selection in (None, [13]):
        rows = summary(read(tmp_path, text, selection))
        assert {1,2,3,8,9,12}.issubset({r['target_line'] for r in rows})
        reset = next(r for r in rows if r['target_line']==3)
        assert reset['ref']=='E5A3C345' and 'NewFrameDef_Thing' in reset['stack_preview']
        assert reset['event']=='mods_reset'
        assert next(r for r in rows if r['target_line']==1)['def_evidence']['def_name']=='DemoDoor'
        assert next(r for r in rows if r['target_line']==9)['ref']=='897BF027'
        if selection is None:
            assert rows[0]['target_line'] in (1,2,3)
    assert len(summary(read(tmp_path, text, [1]))) == 1


def test_duplicate_ref_uses_original_only_for_same_ref(tmp_path):
    orig = "2026-12-21 12:12:00 ERROR [Verse] Exception in update\n[Ref AB233AF1]\n    at Original.Method.Trigger()\n"
    dup = "2026-12-21 12:12:02 ERROR [Verse] Exception in update\n[Ref AB233AF1] Duplicate stacktrace, see ref for original\n"
    rows = summary(read(tmp_path, orig + dup, [5]))
    assert rows[0]['target_line']==1 and 'Original.Method' in rows[0]['stack_preview']
    other = summary(read(tmp_path, orig + dup.replace('AB233AF1','AB233AF2'), [5]))
    assert 'Original.Method' not in str(other)


def test_large_scan_keeps_startup_error_and_latest(tmp_path):
    text = '2026-12-21 10:00:00 WARN [Verse] Resetting mods config and trying again.\n'
    text += ''.join('2026-12-21 10:01:00 INFO [Verse] step %d\n' % i for i in range(80005))
    text += '2026-12-21 10:02:00 ERROR [Verse] Last exception\n'
    data = read(tmp_path, text)
    assert len(data) <= 80000
    assert data[0]['raw_lines']==[1] and data[-1]['raw_lines']==[80007]
