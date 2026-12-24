from pathlib import Path
from types import SimpleNamespace
import json
import os

import pytest

from backend.managers.game_log_archive import capture_logs, history_files
from backend.managers.mgr_game_logs import GameLogManager
from backend.managers.mgr_game import GameManager


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    user = tmp_path / 'profile'
    user.mkdir()
    unity = tmp_path / 'global'
    (unity / "Logs").mkdir(parents=True)
    def paths(filename, *, game_version=""):
        return [str((unity / "Logs" if game_version.startswith("1.7") else unity) / filename)]
    monkeypatch.setattr(GameManager, "get_default_player_log_paths", paths)
    monkeypatch.setattr(GameManager, "get_default_user_data_paths", lambda: [str(unity)])
    return SimpleNamespace(profile_id="test", user_data_path=str(user),
                           backup_dir=str(tmp_path / "backups"), game_version="1.7.5")


def test_restore_read_and_analysis_after_overwrite(ctx, tmp_path):
    game = tmp_path / "global" / "Logs"
    player = game / "Player.log"
    companion = Path(ctx.user_data_path) / "RimCrow_Realtime.log"
    player.write_text("Error original\n  at Test.Mod.Run()\n")
    companion.write_text(json.dumps({"level": "ERROR", "message": "retained diagnostic"}) + "\n")
    capture_logs(ctx)
    player.write_text("new log")
    companion.write_text("")
    reader = GameLogManager(ctx)
    rows = reader.get_log_files_for_root(ctx.user_data_path)
    assert rows[0]['name'] in ('Player.log', 'RimCrow_Realtime.log')
    archives = {row["original"]: row for row in rows if row.get('archived')}
    assert set(archives) == {'Player.log', 'RimCrow_Realtime.log'}
    for name, text in (("Player.log", "Error original"), ("RimCrow_Realtime.log", "retained diagnostic")):
        key = archives[name]["name"]
        assert reader.resolve_log_file_path(key) == archives[name]["path"]
        assert text in reader.read_log_page_for_root(key, ctx.user_data_path)['blocks'][0]['message']
        assert text in reader.get_all_blocks(archives[name]["path"], full_scan=True)[0]['message']
        assert text in reader.get_raw_logs_by_lines(archives[name]["path"], [1])[0]['message']
        assert reader.resolve_log_file_path("../" + key) == ""
        assert 'error' in reader.read_log_page_for_root("../" + key, ctx.user_data_path)
        assert 'error' in reader.read_log_page_for_root(key, str(tmp_path / "other"))
    assert not any(row.get('archived') for row in reader.get_log_files_for_root(str(tmp_path / "other")))


def test_rotations_dedup_empty_and_retention(ctx, tmp_path):
    player = tmp_path / 'global' / 'Logs' / 'Player.log'
    prev = player.with_name('Player-prev.log')
    prev.touch()
    player.write_text('first')
    capture_logs(ctx)
    player.replace(prev)
    player.write_text('other')
    capture_logs(ctx, previous_only=True)
    assert len(history_files(ctx)) == 1
    capture_logs(ctx)
    assert {Path(row['path']).read_text() for row in history_files(ctx)} == {"first", "other"}
    for i in range(20):
        player.write_text(f"version {i}")
        os.utime(player, (2000000000 + i, 2000000000 + i))
        capture_logs(ctx)
    rows = history_files(ctx)
    assert len(rows) == 10
    assert Path(rows[0]["path"]).read_text() == "version 19"
    assert all(Path(row["path"]).read_text().startswith("version 1") for row in rows)
    assert prev.read_text() == 'first'


def test_legacy_paths_and_external_rotation(ctx, tmp_path):
    ctx.game_version = "1.6.4"
    (tmp_path / 'global' / 'Player-prev.log').write_text("legacy")
    (tmp_path / 'global' / 'Player.log').write_text("active")
    (Path(ctx.user_data_path) / "RMM_Realtime-prev.log").write_text('{"message": "legacy"}')
    capture_logs(ctx, previous_only=True)
    assert {Path(row["path"]).name for row in history_files(ctx)} == {"Player.log", "RimCrow_Realtime.log"}
    assert not any(Path(row["path"]).read_text() == 'active' for row in history_files(ctx))


def test_untrusted_paths_and_symlink_exclusion(ctx, tmp_path, monkeypatch):
    reader = GameLogManager(ctx)
    for name in ('../Player.log', 'History_../../../Player.log', 'Player-secret.log', 'Player.log:stream'):
        assert not reader.resolve_log_file_path(name)
    archive = Path(ctx.backup_dir) / "game-log-history"
    archive.mkdir(parents=True)
    linked = archive / '20260101-123400-1111111111111111'
    try:
        linked.symlink_to(tmp_path / 'global' / 'Logs', target_is_directory=True)
    except OSError:
        # Windows without Developer Mode prohibits creating symlinks.
        linked.mkdir()
        (linked / 'Player.log').write_text('untrusted')
        original = Path.is_symlink
        monkeypatch.setattr(Path, 'is_symlink', lambda path: path == linked or original(path))
    (tmp_path / 'global' / 'Logs' / 'Player.log').write_text('untrusted')
    assert history_files(ctx) == []


@pytest.mark.parametrize("workshop", [True, False])
def test_preparation_archives_before_direct_or_steam_launch(ctx, tmp_path, workshop):
    from backend.api import API
    api = API.__new__(API)
    api.active_context = ctx
    api.load_order_mgr = SimpleNamespace(sync_to_game=lambda: True)
    api._sync_runtime_links_for_profile = lambda *a, **kw: SimpleNamespace(ok=True, message="", to_dict=lambda: {})
    player = tmp_path / 'global' / 'Logs' / 'Player.log'
    player.write_text("Error prior launch")
    assert api._prepare_profile_launch(ctx.profile_id, include_workshop=workshop)["ok"]
    player.write_text("")
    rows = history_files(ctx)
    assert Path(rows[0]["path"]).read_text() == "Error prior launch"


def test_external_start_and_exit_hooks(monkeypatch):
    from backend.managers import mgr_game_monitor as gm
    from unittest.mock import Mock, call

    monitor = gm.GameMonitor.__new__(gm.GameMonitor)
    monitor.api = object()
    monitor.runtime_session = gm.RuntimeSession()
    monitor.is_game_running = False
    monitor.manual_override_idle = True
    monitor.running = True
    events = iter([True, False])
    monitor._detect_game_process = lambda: next(events)
    hook = Mock()
    monkeypatch.setattr(gm, "schedule_capture", hook)
    monkeypatch.setattr(gm.EventBus, "emit", lambda *a: None)
    steps = []
    def step(_):
        steps.append(_)
        if len(steps) > 3:
            monitor.running = False
        if not monitor.is_game_running:
            monitor.running = False
    monkeypatch.setattr(gm.time, "sleep", step)
    monitor._monitor_loop()
    # External sessions must never be attributed to an unconfirmed manager trial.
    assert hook.call_args_list == [call(monitor.api, 'default', previous_only=True), call(monitor.api, 'default', external=True)]


def test_later_copy_failure_leaves_previous_snapshot(ctx, tmp_path, monkeypatch):
    from backend.managers import game_log_archive as archive
    player = tmp_path / 'global' / 'Logs' / 'Player.log'
    player.write_text('old')
    capture_logs(ctx)
    player.write_text('new')
    def fail(*_):
        raise OSError("disk full")
    monkeypatch.setattr(archive.os, "replace", fail)
    capture_logs(ctx)
    assert player.read_text() == 'new'
    assert [Path(row["path"]).read_text() for row in history_files(ctx)] == ['old']
