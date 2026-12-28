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


def test_pin_only_newly_localized_online_instances_preserves_draft_metadata_and_game(context, monkeypatch):
    from backend.api import API, ModDAO
    from backend.managers import mgr_files
    from backend.managers.mgr_files import FileManager
    from types import SimpleNamespace

    manager = PlatformLoadOrderManager(context)
    manager.save_active_mods([*ORIGINAL, "p.new", "p.local", "p.failed", "p.other"])
    manager.save_active_mods([CORE, "p.new", "p.local", "p.failed", "example.source_steam", "p.other"])
    original_game = Path(context.mods_config_file).read_bytes()
    before = ET.parse(manager.platform_path)
    before_kept = manager._kept_inactive()
    sources = Path(context.game_install_path) / "catalog"
    rows = []
    for index, name in enumerate(("p.new", "p.local", "p.failed", "p.inactive")):
        src = sources / str(index)
        if name != "p.failed":
            (src / "About").mkdir(parents=True)
            (src / "About/About.xml").write_text(f"<ModMetaData><packageId>{name}</packageId></ModMetaData>")
        rows.append(dict(store="workshop", path=str(src), workshop_id=str(200 + index),
                         path_hash=str(index), name=name, package_id=name))

    api = API.__new__(API)
    api.active_context = context
    api.load_order_mgr = manager
    visible = [rows[0], dict(rows[1], store="self", path_hash="prior-local"), *rows[2:]]
    monkeypatch.setattr(ModDAO, "get_profile_mods", lambda ctx: visible)
    monkeypatch.setattr(ModDAO, "get_localizable_assets", lambda *args: rows)
    monkeypatch.setattr(mgr_files.threading, "Thread", lambda target, **kw: SimpleNamespace(start=target))
    monkeypatch.setattr(mgr_files.EventBus, "resume", lambda: None)
    monkeypatch.setattr(mgr_files.EventBus, "emit_progress", lambda *args, **kw: None)
    events = []
    monkeypatch.setattr(mgr_files.EventBus, "emit", lambda name, data: events.append((name, data)))
    result = api.localize_workshop_mods([row["path_hash"] for row in rows])
    assert result["status"] == "success"
    assert events[-1][1]["success_count"] == 2
    assert events[-1][1]["skipped_count"] == 1  # the self-library copy is already present
    assert not FileManager.localization_busy()
    expected = [CORE, "p.new_steam", "p.local", "p.failed", "example.source_steam", "p.other"]
    assert PlatformLoadOrderManager(context).read_active_mods()["active_mods"] == expected
    after = ET.parse(manager.platform_path)
    for group in ("meta/modIds", "modList/ids"):
        assert [li.text for li in after.findall(group + "/li")] == expected
    for group in ("meta/modSteamIds", "meta/modNames", "modList/names"):
        assert [li.text for li in before.findall(group + "/li")] == [li.text for li in after.findall(group + "/li")]
    assert manager._kept_inactive() == before_kept
    assert Path(context.mods_config_file).read_bytes() == original_game


def test_pin_does_not_resurrect_removed_mod_or_reorder_changes(context):
    manager = PlatformLoadOrderManager(context)
    manager.save_active_mods([CORE, "p.removed", "p.chosen", "p.second"])
    manager.save_active_mods([CORE, "p.second", "p.chosen"])
    manager.pin_workshop_sources({"p.removed", "p.chosen"})
    assert manager.read_active_mods()["active_mods"] == [CORE, "p.second", "p.chosen_steam"]
    original = manager.platform_path.read_bytes()
    assert manager.pin_workshop_sources({"p.chosen"}) == 0
    assert manager.platform_path.read_bytes() == original


def test_inventory_order_reuses_visible_rows_and_skips_import_enrichment(context, monkeypatch):
    manager = PlatformLoadOrderManager(context)
    ids = [CORE, "demo.pair_steam", "demo.stale_steam", "demo.missing_steam", "demo.local"]
    manager.save_active_mods(ids)
    before = manager.platform_path.read_bytes()
    def unexpected(*args, **kwargs):
        pytest.fail("normal platform reads should not build the import preview")
    monkeypatch.setattr(manager, "_enrich_mod_entries", unexpected)
    monkeypatch.setattr(manager, "_build_import_check", unexpected)
    data = manager.read_inventory_order([
        dict(package_id="demo.pair", coexist_workshop_variant={"store": "workshop"}),
        dict(package_id="demo.stale", store="local"),
    ])
    assert data["active_mods"] == [CORE, "demo.pair_steam", "demo.stale", "demo.missing_steam", "demo.local"]
    assert data["version_token"] == manager._build_version_token(str(manager.platform_path), data["active_mods"])
    assert manager.platform_path.read_bytes() == before
    manager.platform_path.write_bytes(b"<bad")
    with pytest.raises(Exception):
        manager.read_inventory_order([])
    assert manager.platform_path.read_bytes() == b"<bad"
