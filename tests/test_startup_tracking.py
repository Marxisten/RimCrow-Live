import time
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest
from backend.managers.startup_tracking import configure, apply_pending, live_stage


def original(root, extra=""):
    folder = root / "Config"
    folder.mkdir(exist_ok=True)
    file = folder / "Mod_3535481557_LoadingProgressMod.xml"
    file.write_text('<?xml version="1.0" encoding="utf-8"?>\n<SettingsBlock>\n'
                    '<ModSettings Class="ilyvion.LoadingProgress.Settings">\n'
                    '<!--keep--><loadingTimes><li>3173.67505</li></loadingTimes>\n'
                    f'{extra}</ModSettings>\n</SettingsBlock>', encoding="utf-8")
    return file


def test_off_by_default_no_touch_and_reversible(tmp_path):
    path = original(tmp_path, "<timeHarmonyHooks>False</timeHarmonyHooks>")
    before = path.read_bytes()
    assert not configure(tmp_path)["enabled"]
    assert not (tmp_path / "RimCrowStartup").exists()
    assert configure(tmp_path, True)["enabled"]
    xml = ET.parse(path).find("ModSettings")
    assert xml.findtext("autoSaveStartupImpactReport") == xml.findtext("trackStartupLoadingImpact") == "True"
    assert xml.findtext("timeHarmonyHooks") == "False"
    assert b"<!--keep-->" in path.read_bytes()
    assert any(f.read_bytes() == before for f in (tmp_path / "RimCrowStartup").glob("*.bak"))
    assert not configure(tmp_path, False)["enabled"]
    assert path.read_bytes() == before


def test_partial_settings_survive_scribe_resave(tmp_path):
    path = original(tmp_path, "<trackStartupLoadingImpact>True</trackStartupLoadingImpact>")
    configure(tmp_path, True)
    configure(tmp_path, True)
    path.write_bytes(path.read_bytes().replace(b"3173.67505", b"139.42"))
    assert not configure(tmp_path, False)["enabled"]
    node = ET.parse(path).find("ModSettings")
    assert node.findtext("trackStartupLoadingImpact") == "True"
    assert node.find("autoSaveStartupImpactReport") is None
    assert node.findtext("loadingTimes/li") == "139.42"


def test_running_change_is_queued_not_written_and_can_be_cancelled(tmp_path):
    path = original(tmp_path)
    before = path.read_bytes()
    state = configure(tmp_path, True, running=True)
    assert state["enabled"] and state["pending"] and path.read_bytes() == before
    assert not configure(tmp_path, False, running=True)["pending"]
    assert not apply_pending(tmp_path) and path.read_bytes() == before
    configure(tmp_path, True, running=True)
    assert apply_pending(tmp_path)
    assert configure(tmp_path)["enabled"] and not configure(tmp_path)["pending"]
    assert not apply_pending(tmp_path)


def test_first_run_known_folder_and_conflicting_configs(tmp_path):
    (tmp_path / "Config").mkdir()
    assert not configure(tmp_path)["available"]
    assert configure(tmp_path, True, folder="3535481557")["enabled"]
    path = tmp_path / "Config/Mod_3535481557_LoadingProgressMod.xml"
    other = tmp_path / "Config/Mod_Alternate_LoadingProgressMod.xml"
    other.write_bytes(path.read_bytes())
    assert not configure(tmp_path)["available"]
    assert configure(tmp_path, folder="3535481557")["enabled"]
    assert not configure(tmp_path, False, folder="3535481557")["enabled"]
    assert b"trackStartupLoadingImpact" in other.read_bytes()


def test_refuse_malformed_external_config_and_bad_writes(tmp_path):
    path = original(tmp_path)
    for raw in (b"not XML", b'<!DOCTYPE x [<!ENTITY a SYSTEM "file:///xx">]><x>&a;</x>',
                b'<SettingsBlock><ModSettings Class="other"/></SettingsBlock>'):
        path.write_bytes(raw)
        with pytest.raises(ValueError):
            configure(tmp_path, True)
        assert path.read_bytes() == raw
    for folder in ["../mod", "..\\x", "a:b"]:
        with pytest.raises(ValueError):
            configure(tmp_path, True, folder=folder)
    with pytest.raises(ValueError):
        configure(tmp_path, "false")


def test_stage_markers_are_bounded_and_stale_marker_is_not_live(tmp_path):
    path = tmp_path / "StartupImpactInProgress.txt"
    stamp = int(time.time()) - 10
    ticks = stamp * 10_000_000 + 621355968000000000
    path.write_text(f"version=1\nstartedAtUtcTicks={ticks}\nmodListHash=-1\nmodsLoaded=1149\nstage=ApplyPatches\n")
    assert live_stage(tmp_path, False)["state"] == "interrupted"
    data = live_stage(tmp_path, True)
    assert (data["state"], data["stage"], data["count"]) == ("loading", "ApplyPatches", 1149)
    assert 10000 <= data["elapsed_ms"] <= 14000
    assert live_stage(tmp_path, True, process_started=stamp + 9)["state"] != "loading"
    path.write_text("version=1\nstage=../not-a-stage\n")
    assert live_stage(tmp_path, True) is None


def test_explicit_off_without_previous_rimcrow_state_stops_tracking_and_autosave(tmp_path):
    path = original(tmp_path, "<trackStartupLoadingImpact>True</trackStartupLoadingImpact>"
                    "<autoSaveStartupImpactReport>True</autoSaveStartupImpactReport>")
    assert configure(tmp_path)["enabled"]
    assert not configure(tmp_path, False)["enabled"]
    node = ET.parse(path).find("ModSettings")
    assert node.findtext("trackStartupLoadingImpact", "False") == "False"
    assert node.findtext("autoSaveStartupImpactReport", "False") == "False"
    assert node.findtext("loadingTimes/li") == "3173.67505"
