from pathlib import Path
import threading
from unittest.mock import Mock, patch

import pytest

from backend.managers.steam_channel import SteamChannel, steam_channel
from backend.managers.mgr_steam import SteamManager
from backend.managers.mod_trash import mod_trash


def test_probe_measures_transfer_rejects_portal_and_caches():
    channel = SteamChannel()
    replies = [(65536, 300), (65536, 410), (0, 900)]
    with patch.object(channel, "_read_sample", side_effect=replies) as read:
        report = channel.measure("")
        assert report["successes"] == 2
        assert report["samples"] == 3 and report["bytes"] == 131072
        assert report["state"] == "unstable"
        assert channel.measure("") == report
        assert read.call_count == 3
    fake = Mock(status_code=200)
    fake.raw.read.return_value = b"<html>" + b"x" * 65536
    session = Mock()
    session.get.return_value.__enter__ = Mock(return_value=fake)
    session.get.return_value.__exit__ = Mock(return_value=False)
    with patch("requests.Session") as requests_session:
        requests_session.return_value.__enter__.return_value = session
        count, _ = channel._read_sample("")
        assert not count


def test_tunnel_is_scoped_to_download_process(monkeypatch):
    monkeypatch.setenv("https_proxy", "http://old.invalid")
    monkeypatch.setenv("no_proxy", "*")
    env = steam_channel.process_env("http://127.0.0.1:7897")
    assert env["HTTPS_PROXY"] == "http://127.0.0.1:7897"
    assert not any(k.lower() == "no_proxy" for k in env)
    import os
    assert os.environ.get("https_proxy") == "http://old.invalid"


@pytest.fixture
def channel(tmp_path, monkeypatch):
    monkeypatch.setattr(mod_trash, "root", tmp_path / "trash")
    obj = SteamChannel()
    monkeypatch.setattr(obj, "ready", lambda: True)
    monkeypatch.setattr(obj, "proxy", lambda: "http://127.0.0.1:7897")
    return obj


def prepare_file(path):
    about = path / "About"
    about.mkdir(parents=True)
    (about / "About.xml").write_text("<ModMetaData><packageId>test.example</packageId></ModMetaData>")


def test_staging_validates_and_does_not_resurrect_or_overwrite(channel, tmp_path):
    destination = tmp_path / "mods" / "452"
    with patch.object(channel, "_run", return_value="ok"):
        assert channel.transfer("452", destination) == "invalid"
    assert not destination.exists()

    def run(wid, path, *args):
        assert not destination.exists()
        prepare_file(path)
        return "ok"

    with patch.object(channel, "_run", side_effect=run) as invoke:
        assert channel.transfer("452", destination) == "ok"
        assert (destination / "About/PublishedFileId.txt").read_text() == "452"
        assert channel.transfer("452", destination) == "exists"
        mod_trash.put({"path": str(destination), "workshop_id": "452", "name": "Test"})
        assert channel.transfer("452", destination) == "trash"
        assert not destination.exists()
        assert invoke.call_count == 1


def test_failed_or_cancelled_transfer_is_never_published(channel, tmp_path):
    dest = tmp_path / "mods" / "123"

    def interrupted(wid, path, *args):
        prepare_file(path)
        return "timeout"

    with patch.object(channel, "_run", side_effect=interrupted):
        assert channel.transfer("123", dest) == "timeout"
        assert not dest.exists()
        assert not list(dest.parent.iterdir())
        assert channel.transfer("../123", dest) == "invalid"
        assert channel.transfer("123", dest, lambda: True) == "cancelled"


def test_login_retry_messages_cannot_extend_connection_deadline(channel, tmp_path):
    fake = Mock()
    fake.__enter__ = Mock(return_value=fake)
    fake.__exit__ = Mock(return_value=False)
    fake.poll.side_effect = [None, None, None, None, 1]
    with patch("backend.managers.steam_channel.subprocess.Popen", return_value=fake), \
         patch("backend.managers.steam_channel.os.fstat", side_effect=[Mock(st_size=n) for n in range(1, 8)]), \
         patch("backend.managers.steam_channel.time.monotonic", side_effect=iter(range(0, 500, 18))), \
         patch("backend.managers.steam_channel.time.sleep"):
        assert channel._run("123", tmp_path / "item", "http://127.0.0.1:7897", lambda: False, 180) == "timeout"
    fake.kill.assert_called_once()


def test_recent_workshop_failure_cools_down_tunnel_not_native_downloads(channel, tmp_path):
    with patch.object(channel, "measure", return_value={"state": "stable", "successes": 3}), \
         patch.object(channel, "_run", return_value="timeout"):
        assert channel.transfer("123", tmp_path / "123") == "timeout"
        report = channel.preflight()
        assert not report["enabled"]
        assert report["proxy"]["state"] == "stable"


def test_singleton_retry_once_and_skips_permanent_failures():
    manager = Mock(spec=SteamManager)
    manager._is_steamcmd_task_cancelled.return_value = False
    manager._run_single_steamcmd_batch.return_value = {}
    for ids, count in [(["111"], 1), ([], 0)]:
        manager._run_single_steamcmd_batch.reset_mock()
        SteamManager._retry_steamcmd_batch(manager, retry_ids=ids, task_id="task", current_env={},
            completed_ids=set(), failed_ids=set(), current_item_idx_ref=[0], total_items=1,
            workshop_log_path=Path("test.log"), target_dir="target", debug_show_console=False, depth=0)
        assert manager._run_single_steamcmd_batch.call_count == count


def test_steamcmd_item_failures_are_scoped_and_not_all_network_errors(tmp_path):
    log = tmp_path / "workshop_log.txt"
    log.write_text(
        "Download item 008 result : OK\n"
        "Get details for item 111 failed : File Not Found\n"
        "Get details for item 222 failed : Access Denied\n"
        "Download item 333 result : Timeout\n"
        "Download item 444 result : OK\n", encoding="utf-8")
    completed, failed, unavailable = set(), set(), set()
    manager = Mock(spec=SteamManager)
    SteamManager._consume_steamcmd_log_progress(manager, log, 0, completed, failed, 0, 4, "t", "dir",
        batch_ids={"111", "222", "333", "444"}, unavailable=unavailable)
    assert completed == {"444"}
    assert failed == {"111", "222", "333"}
    assert unavailable == {"111", "222"}


def test_real_manager_uses_tunnel_for_new_and_preserves_existing(tmp_path, monkeypatch):
    from backend.settings import settings
    monkeypatch.setattr(settings.config, "self_mods_path", str(tmp_path))
    manager = Mock(spec=SteamManager)
    manager._is_steamcmd_task_cancelled.return_value = False
    prepare_file(tmp_path / "123")
    done, failed = set(), {"456"}
    with patch.object(steam_channel, "transfer", return_value="ok") as run:
        SteamManager._try_managed_tunnel(manager, ["123", "456"], "t", 2, done, failed, str(tmp_path))
    assert run.call_count == 1 and run.call_args.args[0] == "456"
    assert done == {"456"} and not failed


@pytest.mark.parametrize("outcome", ["timeout", "ok"])
def test_managed_tunnel_completion_or_native_fallback(channel, tmp_path, monkeypatch, outcome):
    from backend.settings import settings
    monkeypatch.setattr(settings.config, "self_mods_path", str(tmp_path))
    monkeypatch.setattr(settings.config, "steamcmd_mods_path", str(tmp_path))
    monkeypatch.setattr(settings.config.network, "steam_download_tunnel", True)
    m = SteamManager.__new__(SteamManager)
    m.steamcmd_dir = str(tmp_path)
    m._steamcmd_lock = threading.Lock()
    m._steamcmd_processes = {}
    m._steamcmd_cancelled = set()
    m._emit_progress_event = Mock()
    m.reload_paths_from_settings = Mock()
    m._build_steamcmd_process_env = Mock(return_value={})
    def native(**kwargs):
        kwargs["completed_ids"].add("123")
        kwargs["current_item_idx_ref"][0] += 1
        return {}
    m._run_single_steamcmd_batch = Mock(side_effect=native)
    refreshed = Mock()
    with patch.object(steam_channel, "proxy", return_value="http://127.0.0.1:7897"), \
         patch.object(steam_channel, "preflight", return_value={"enabled": True, "proxy": {"successes": 3}}), \
         patch.object(steam_channel, "transfer", return_value=outcome):
        m._run_steamcmd_process(["123"], "t", refreshed)
    assert m._run_single_steamcmd_batch.call_count == int(outcome == "timeout")
    refreshed.assert_called_once()
    assert m._emit_progress_event.call_args.args[2] == 100
