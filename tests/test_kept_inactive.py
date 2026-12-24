from pathlib import Path
from xml.etree import ElementTree as ET
from tests.test_platform_order import context, CORE, game_xml, disk_ids
from backend.managers.mgr_platform_order import PlatformLoadOrderManager

EB, OPT, OWNER = "v1024.ebframework", "taranchuk.performanceoptimizer", "akarthus.thecosmicodyssey.bionic"

def test_keep_inactive_in_platform_only_until_user_reactivates(context):
    game = Path(context.mods_config_file)
    original = [CORE, EB, OPT, OWNER]
    game.write_text(game_xml(original))
    mgr = PlatformLoadOrderManager(context)
    assert mgr.read_active_mods()["active_mods"] == original
    current = [CORE, OPT, OWNER]
    assert mgr.save_active_mods(current)
    assert disk_ids(game) == original
    game.write_text(game_xml([CORE]))
    for _ in range(2):
        mgr = PlatformLoadOrderManager(context)
        saved = mgr.read_active_mods()
        assert saved["active_mods"] == current
        assert saved["keep_inactive"] == [EB]
        assert mgr.save_active_mods(current, is_dirty=False)
    assert mgr.sync_to_game()
    assert disk_ids(game) == current
    assert not ET.parse(game).findall(".//rimCrowKeepInactive")
    assert mgr.save_active_mods([CORE, EB, OPT+"_steam"])
    saved = PlatformLoadOrderManager(context).read_active_mods()
    assert saved["keep_inactive"] == [OWNER]
    assert saved["active_mods"] == [CORE, EB, OPT+"_steam"]


def test_concurrent_saves_from_same_baseline_only_apply_once(context, monkeypatch):
    """A second click cannot silently reintroduce the Mod removed by the first save."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from backend.api import API

    api = object.__new__(API)
    api.active_context = context
    api._get_runtime_session_data = lambda: {"state": "idle"}
    api.load_order_mgr = mgr = PlatformLoadOrderManager(context)
    Path(context.mods_config_file).write_text(game_xml([CORE, EB, OPT]))
    initial = mgr.read_active_mods()["version_token"]
    first_checked, second_started, second_checked = Event(), Event(), Event()
    check = mgr.is_version_token_stale

    def check_then_pause(token):
        result = check(token)
        if not first_checked.is_set():
            first_checked.set()
            assert second_started.wait(timeout=5)
            second_checked.wait(timeout=0.25)
        else:
            second_checked.set()
        return result

    def second_save():
        second_started.set()
        return api.load_order_save_with_token([CORE, EB], True, initial)

    monkeypatch.setattr(mgr, "is_version_token_stale", check_then_pause)
    with ThreadPoolExecutor(max_workers=2) as jobs:
        first = jobs.submit(api.load_order_save_with_token, [CORE, OPT], True, initial)
        assert first_checked.wait(timeout=5)
        second = jobs.submit(second_save)
        assert first.result(timeout=10)["status"] == "success"
        assert second.result(timeout=10)["data"]["status"] == "conflict"
    assert mgr.read_active_mods()["active_mods"] == [CORE, OPT]
    assert mgr.read_active_mods()["keep_inactive"] == [EB]
