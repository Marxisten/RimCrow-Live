"""The manager's per-profile list survives RimWorld resetting ModsConfig.xml."""
from dataclasses import replace
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from backend.managers import mgr_profile
from backend.managers.mgr_load_order import LoadOrderManager
from backend.managers.mgr_platform_order import PlatformLoadOrderManager
from backend.managers.mgr_profile import ProfileContext


CORE = "ludeon.rimworld"
DLC = "ludeon.rimworld.odyssey"
ORIGINAL = ["brrainz.harmony", CORE, DLC, "example.source_steam"]
EDITED = [CORE, DLC, "example.utility", "example.source_steam"]


def game_xml(ids):
    items = "".join(f"<li>{token}</li>" for token in ids)
    return (
        "<ModsConfigData><version>1.7.5041</version>"
        f"<activeMods>{items}</activeMods>"
        f"<knownExpansions><li>{DLC}</li></knownExpansions></ModsConfigData>"
    )


def disk_ids(path):
    return [li.text for li in ET.parse(path).findall("./activeMods/li")]


@pytest.fixture
def context(tmp_path, monkeypatch):
    monkeypatch.setattr(mgr_profile, "BACKUP_DIR", tmp_path / "backups")
    monkeypatch.setattr(mgr_profile, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(LoadOrderManager, "_enrich_mod_entries", lambda self, entries: entries)
    monkeypatch.setattr(LoadOrderManager, "_build_import_check",
                        lambda self, parsed: {"summary": {}, "items": []})
    game = tmp_path / "game"
    user = tmp_path / "user"
    game.mkdir()
    user.mkdir()
    ctx = ProfileContext(
        profile_id="default", game_version="1.7.5041", game_install_path=str(game),
        user_data_path=str(user), prefer_steam_launch=False, use_workshop_mods=True, use_self_mods=False,
    )
    ctx.ensure_directories()
    Path(ctx.mods_config_file).write_text(game_xml(ORIGINAL), encoding="utf-8")
    return ctx


def test_source_preview_is_read_only_and_only_returns_pairs(context, monkeypatch):
    from backend.api import API, ModDAO

    api = API.__new__(API)
    api.active_context = replace(context, prefer_steam_launch=True, use_workshop_mods=False)
    before = Path(context.mods_config_file).read_bytes()
    original = api.active_context

    def inventory(preview):
        assert preview.use_self_mods and preview.prefer_steam_launch and not preview.use_workshop_mods
        return [
            {"package_id": "Local", "path": "Mods/Local"},
            {"package_id": "A", "path": "Mods/a", "coexist_workshop_variant": {"path": "Steam/a"}},
            {"package_id": "B", "path": "Mods/b", "coexist_workshop_variant": {}},
            {"package_id": "C", "path": "Mods/c", "has_package_conflict": True,
             "coexist_workshop_variant": {"path": "Steam/c"}},
        ]

    monkeypatch.setattr(ModDAO, "get_profile_mods", inventory)
    result = api.mods_preview_source_pairs()
    assert result["data"] == {"profile_id": "default", "package_ids": ["a"]}
    assert api.active_context is original and not api.active_context.use_self_mods
    assert Path(context.mods_config_file).read_bytes() == before
    assert not PlatformLoadOrderManager(context).platform_path.exists()


def test_mixed_source_batch_preserves_slots_across_save_reopen_and_sync(context):
    manager = PlatformLoadOrderManager(context)
    game = Path(context.mods_config_file)
    before = game.read_bytes()
    ids = [CORE, DLC] + [f"sample.mod{i}" + ("_steam" if i % 2 else "") for i in range(1071)]
    assert manager.save_active_mods(ids, is_dirty=True)
    assert game.read_bytes() == before
    reopened = PlatformLoadOrderManager(context)
    assert reopened.read_active_mods()["active_mods"] == ids
    assert reopened.sync_to_game()
    assert disk_ids(game) == ids


def test_sync_precedes_launch_and_failure_blocks_startup(context, monkeypatch):
    from backend.api import API
    from unittest.mock import Mock

    api = API.__new__(API)
    api.active_context = context
    api.load_order_mgr = PlatformLoadOrderManager(context)
    api.load_order_mgr.save_active_mods(EDITED)
    links = Mock(ok=False)
    api._sync_runtime_links_for_profile = Mock(return_value=links)
    assert not api._prepare_profile_launch("default", False)['ok']
    assert disk_ids(context.mods_config_file) == ORIGINAL
    links.ok = True
    assert api._prepare_profile_launch("default", False)['ok']
    assert disk_ids(context.mods_config_file) == EDITED
    monkeypatch.setattr(api.load_order_mgr, "sync_to_game", Mock(side_effect=OSError("locked")))
    failure = api._prepare_profile_launch("default", True)
    assert not failure["ok"] and failure["mode"] == "order-sync-failed"


def test_seed_once_save_separately_and_explicitly_sync(context):
    game = Path(context.mods_config_file)
    before = game.read_bytes()
    manager = PlatformLoadOrderManager(context)
    initial = manager.read_active_mods()
    assert initial["active_mods"] == ORIGINAL
    assert manager.platform_path.is_file() and manager.platform_path != game
    assert Path(initial["version_token"]["path"]) == manager.platform_path
    assert manager.save_active_mods(EDITED, is_dirty=True)
    assert game.read_bytes() == before
    assert manager.read_active_mods(str(game))["active_mods"] == ORIGINAL
    assert manager.read_active_mods()["active_mods"] == EDITED
    assert manager.is_version_token_stale(initial["version_token"])[0]

    reopened = PlatformLoadOrderManager(context)
    assert reopened.read_active_mods()["active_mods"] == EDITED
    assert reopened.sync_to_game() is True
    assert disk_ids(game) == EDITED
    assert ET.parse(game).findtext("./knownExpansions/li") == DLC


@pytest.mark.parametrize("external_change", [
    "", "<ModsConfigData>", game_xml([]), game_xml([CORE, DLC]), game_xml([CORE, "external.mod"]),
], ids=["truncated", "malformed", "empty-list", "game-reset", "external-edit"])
def test_game_changes_never_replace_platform_or_invalidate_its_token(context, external_change):
    manager = PlatformLoadOrderManager(context)
    token = manager.read_active_mods()["version_token"]
    before = manager.platform_path.read_bytes()
    game = Path(context.mods_config_file)
    game.write_text(external_change, encoding="utf-8")
    reopened = PlatformLoadOrderManager(context)
    assert reopened.read_active_mods()["active_mods"] == ORIGINAL
    assert reopened.is_version_token_stale(token) == (False, token)
    assert reopened.platform_path.read_bytes() == before
    assert game.read_text(encoding="utf-8") == external_change


def test_core_only_is_a_deliberate_platform_choice(context):
    manager = PlatformLoadOrderManager(context)
    manager.read_active_mods()
    assert manager.save_active_mods([CORE], is_dirty=True)
    assert disk_ids(context.mods_config_file) == ORIGINAL
    reopened = PlatformLoadOrderManager(context)
    assert reopened.read_active_mods()["active_mods"] == [CORE]
    assert reopened.sync_to_game() is True
    assert disk_ids(context.mods_config_file) == [CORE]


def test_profiles_sharing_game_folder_have_separate_platform_lists(context):
    other = replace(context, profile_id="other")
    other.ensure_directories()
    first = PlatformLoadOrderManager(context)
    second = PlatformLoadOrderManager(other)
    assert first.read_active_mods()["active_mods"] == second.read_active_mods()["active_mods"] == ORIGINAL
    assert first.platform_path != second.platform_path
    assert first.save_active_mods(EDITED, is_dirty=True)
    assert first.sync_to_game() is True
    assert PlatformLoadOrderManager(other).read_active_mods()["active_mods"] == ORIGINAL
    assert PlatformLoadOrderManager(context).read_active_mods()["active_mods"] == EDITED


def test_explicit_export_does_not_replace_either_list(context, tmp_path):
    manager = PlatformLoadOrderManager(context)
    manager.read_active_mods()
    assert manager.save_active_mods(EDITED, is_dirty=True)
    export = tmp_path / "external.xml"
    assert manager.save_active_mods([CORE], target_path=str(export), is_dirty=True)
    assert manager.read_active_mods(str(export))["active_mods"] == [CORE]
    assert manager.read_active_mods()["active_mods"] == EDITED
    assert disk_ids(context.mods_config_file) == ORIGINAL


@pytest.mark.parametrize("broken", [b"", b"<ModsConfigData>"])
def test_corrupt_platform_never_writes_an_empty_game_list(context, broken):
    manager = PlatformLoadOrderManager(context)
    manager.read_active_mods()
    game = Path(context.mods_config_file)
    before = game.read_bytes()
    manager.platform_path.write_bytes(broken)
    with pytest.raises(Exception):
        manager.sync_to_game()
    assert game.read_bytes() == before
