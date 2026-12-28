"""Live40: incremental mode, denied junctions and launch diagnostics."""
import os
import threading
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from backend.api import API, LaunchPreparationError
from backend.managers.mgr_files import FileManager
from backend.settings import SettingsManager, settings


@pytest.mark.parametrize("raw, expected", [
    ("incremental", False), ("full", True), ("false", False), ("true", True),
    (False, False), (True, True), (None, False), ("unknown", False),
])
def test_load_and_ui_save_normalize_link_mode(raw, expected):
    manager = object.__new__(SettingsManager)
    manager._apply_config_fragment({"link_deployment_mode_full": raw})
    assert manager.config.link_deployment_mode_full is expected
    assert manager.to_storage_dict()["link_deployment_mode_full"] is expected


@pytest.fixture
def deployment(tmp_path):
    root = tmp_path / "Mods"
    source = tmp_path / "toolmods" / "RimCrowCompanion"
    root.mkdir()
    source.mkdir(parents=True)
    (source / "original").write_text("keep")
    dest = root / "_Link_RimCrowCompanion"
    return root, source, dest


@pytest.mark.parametrize("mode, full", [
    ("incremental", False), (False, False), ("false", False), ("unknown", False),
    ("full", True), (True, True),
])
def test_sync_reuses_link_unless_full_was_explicit(deployment, mode, full):
    root, source, dest = deployment
    FileManager._create_directory_link(str(source), str(dest))
    before = dest.lstat()
    with patch.object(settings.config, "link_deployment_mode_full", mode), \
            patch.object(FileManager, "_create_directory_link", wraps=FileManager._create_directory_link) as create:
        result = FileManager.sync_managed_links(str(root), [str(source)])
    assert result.ok and result.status == ("deployed" if full else "noop")
    assert create.call_count == int(full)
    if not full:
        assert os.path.samestat(before, dest.lstat())
    assert dest.samefile(source) and list(root.iterdir()) == [dest]


def deny_junction(source, path):
    # Windows can create a normal directory before assigning a reparse point fails.
    Path(path).mkdir()
    raise PermissionError(13, "Access denied")


@pytest.mark.parametrize("has_old", [True, False])
def test_denied_create_never_poison_next_scan_or_destroy_old_link(deployment, has_old):
    root, source, dest = deployment
    if has_old:
        FileManager._create_directory_link(str(source), str(dest))
        before = dest.lstat()
    with patch.object(settings.config, "link_deployment_mode_full", True), \
            patch.object(FileManager, "_create_directory_link", side_effect=deny_junction) as create:
        result = FileManager.sync_managed_links(str(root), [str(source)])
    assert not result.ok and not result.rollback_errors
    assert create.call_count == 1
    assert list(root.iterdir()) == ([dest] if has_old else [])
    if has_old:
        assert dest.samefile(source) and os.path.samestat(before, dest.lstat())
    assert (source / "original").read_text() == "keep"
    assert FileManager.sync_managed_links(str(root), [str(source)]).ok
    assert dest.samefile(source)


def test_denied_creation_preserves_unexpected_nonempty_directory(deployment):
    root, source, dest = deployment
    def fail_with_data(src, path):
        folder = Path(path)
        folder.mkdir()
        (folder / "unrelated").write_text("preserve")
        raise PermissionError(13, "Access denied")
    with patch.object(FileManager, "_create_directory_link", side_effect=fail_with_data):
        result = FileManager.sync_managed_links(str(root), [str(source)])
    assert not result.ok and result.rollback_errors
    assert not os.path.lexists(dest)
    assert [p.read_text() for p in root.rglob("unrelated")] == ["preserve"]


@pytest.mark.parametrize("occupied", [True, False])
def test_launch_explains_blocker_without_leaking_full_paths(deployment, occupied):
    root, source, dest = deployment
    if occupied:
        dest.mkdir()
        previous = dest.lstat()
    with patch.object(FileManager, "_create_directory_link", side_effect=deny_junction):
        result = FileManager.sync_managed_links(str(root), [str(source)])
    assert not result.ok
    if occupied:
        assert os.path.samestat(previous, dest.lstat()) and not any(dest.iterdir())
    api = object.__new__(API)
    api._runtime_context_lock = threading.RLock()
    api._prepare_profile_launch = Mock(return_value={"ok": False, "message": result.message, "runtime_sync": result.to_dict()})
    api._get_runtime_session_manager = Mock()
    api._get_runtime_session_manager.return_value.mark_launch_failed.return_value = {}
    api.game_mgr = Mock()
    response = api._launch_steam_managed_profile("default", [], Mock())
    assert response["data"]["action"] == "launch_prepare_failed"
    assert response["message_key"] == ("api.game.link_path_occupied" if occupied else "api.game.link_access_denied")
    assert response["message_params"]["name"] == dest.name
    assert str(root) not in str(response)
    with pytest.raises(LaunchPreparationError) as error:
        api._launch_profile_with_runtime_links("default", "fake")
    assert error.value.runtime_sync == result.to_dict()
    api.game_mgr.launch_game.assert_not_called()


def test_unrelated_launch_failure_stays_generic():
    api = object.__new__(API)
    api._get_runtime_session_manager = Mock()
    api._get_runtime_session_manager.return_value.mark_launch_failed.return_value = {}
    response = api._build_launch_prepare_failure("default", "private-path-not-for-ui")
    assert response["message_key"] == "api.game.launch_prepare_failed"
    assert "private-path-not-for-ui" not in str(response)
