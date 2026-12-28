import time
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.api import API
from backend.managers.mgr_game_monitor import GameMonitor, RuntimeSession


def monitor_for(root):
    m = GameMonitor.__new__(GameMonitor)
    m.api = SimpleNamespace(steam_mgr=SimpleNamespace(steam_dir=root),
                            profile_mgr=SimpleNamespace(update_profile=Mock()))
    m.runtime_session = RuntimeSession()
    m.is_game_running = False
    m._detect_game_process = Mock(return_value=False)
    return m


def write_log(root, rows):
    path = root / "logs" / "workshop_log.txt"
    path.parent.mkdir(exist_ok=True)
    with path.open("w", encoding="utf-8") as out:
        for ts, app_id, message in rows:
            date = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts / 1000))
            out.write(f"[{date}] [AppID {app_id}] {message}\n")


START = "Starting Workshop download job ( updating )"
END = "Finished Workshop download job : No Error"


@pytest.mark.parametrize("mode", ["steam_client", "steam_url"])
def test_rimworld_workshop_wait_keeps_profile_and_stops_after_grace(tmp_path, mode):
    monitor = monitor_for(tmp_path)
    s = monitor.begin_launch("colony", mode)
    t = s.requested_at
    write_log(tmp_path, [(t + 2000, 294100, START), (t + 62000, 111, END)])
    assert monitor.expire_launch_if_needed(t + 60000) is None
    assert monitor.expire_launch_if_needed(t + 130000) is None
    assert monitor.get_runtime_session().state == "launching"
    assert monitor.get_runtime_session().deadline_at > t + 130000
    assert monitor.get_runtime_session().workshop_pending
    write_log(tmp_path, [(t + 2000, 294100, START), (t + 131000, 294100, END)])
    assert monitor.expire_launch_if_needed(t + 133000) is None
    assert not monitor.get_runtime_session().workshop_pending
    running, payload = monitor.mark_running()
    assert running.source == "manager" and payload["profile_id"] == "colony"


def test_download_before_request_or_other_game_does_not_hold_launch(tmp_path):
    monitor = monitor_for(tmp_path)
    s = monitor.begin_launch("colony", "steam_url")
    write_log(tmp_path, [(s.requested_at - 120000, 294100, START), (s.requested_at + 1000, 9, START)])
    assert monitor.expire_launch_if_needed(s.deadline_at + 1).failure_reason == "launch_timeout"


def test_bad_log_and_direct_launch_do_not_prevent_expiry(tmp_path):
    monitor = monitor_for(tmp_path)
    s = monitor.begin_launch("colony", "direct")
    write_log(tmp_path, [(s.requested_at + 2000, 294100, START)])
    assert monitor.expire_launch_if_needed(s.requested_at + 60001).failure_reason == "launch_timeout"
    (tmp_path / "logs/workshop_log.txt").write_bytes(b"\xff[Bad Date] [AppID 294100] bad\n")
    s = monitor.begin_launch("colony", "steam_url")
    assert monitor.expire_launch_if_needed(s.deadline_at + 1).failure_reason == "launch_timeout"


def test_unfinished_job_has_upper_bound(tmp_path):
    monitor = monitor_for(tmp_path)
    s = monitor.begin_launch("colony", "steam_client")
    write_log(tmp_path, [(s.requested_at + 1000, 294100, START)])
    assert monitor.expire_launch_if_needed(s.requested_at + 60000) is None
    assert monitor.expire_launch_if_needed(s.requested_at + 3600000).failure_reason == "launch_timeout"


@pytest.mark.parametrize("appears_during_prepare", [False, True])
def test_retry_does_not_submit_or_clobber_game_if_it_already_started(tmp_path, appears_during_prepare):
    api = API.__new__(API)
    api._runtime_context_lock = threading.RLock()
    api.game_monitor = monitor_for(tmp_path)
    api.steam_mgr = Mock()
    api.game_monitor._detect_game_process.side_effect = [False, True] if appears_during_prepare else [True]
    api._prepare_profile_launch = Mock(return_value={"ok": True})
    response = api._launch_steam_managed_profile("colony", [], api.game_monitor, "steam_url")
    assert response["data"]["already_running"]
    assert api._prepare_profile_launch.call_count == int(appears_during_prepare)
    assert api.game_monitor.runtime_session.state != "launching"
    api.steam_mgr.launch_via_steam_url.assert_not_called()


@pytest.mark.parametrize("action", ["continue", "retry_steam_url", "retry_steam_client"])
def test_late_direct_or_steam_retry_is_noop_before_synchronizing(tmp_path, action):
    api = API.__new__(API)
    api.game_monitor = monitor_for(tmp_path)
    api.game_monitor._detect_game_process.return_value = True
    api.profile_mgr = Mock()
    api._prepare_profile_launch = Mock()
    reply = api.game_launch_resolve_warning("colony", action)
    assert reply["data"]["already_running"]
    api._prepare_profile_launch.assert_not_called()
    api.profile_mgr.get_profile.assert_not_called()
