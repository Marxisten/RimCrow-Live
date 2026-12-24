from pathlib import Path
from types import SimpleNamespace
import pytest

from backend.api import API
from backend.managers.mgr_game import GameManager
from backend.managers.mgr_game_logs import GameLogManager
from backend.managers.game_log_archive import capture_logs, history_files
from backend.managers.performance_sampler import configure_sampling


@pytest.fixture
def logs(tmp_path, monkeypatch):
    root = tmp_path / "Logs"
    root.mkdir()
    player = root / "Player.log"
    prefix = "=== Waylith log ===\nStarted:   2026-12-23 21:00:00.000 +08:00\nProcess:   pid 381\n"
    text = prefix + "2026-12-23 21:00:02.000  WARN [Verse] Test\n   at Demo.View()\n"
    player.write_text(text, encoding="utf8")
    timing = root / "RimCrowTiming" / "20261223210000000-381.jsonl"
    timing.parent.mkdir()
    timing.write_text('{"time":"2026-12-23 21:00:02.100","kind":"click","ms":143,"target":"thing:Steel"}\n')
    monkeypatch.setattr(GameManager, "get_default_player_log_paths", lambda filename, **kw: [str(root / filename)])
    ctx = SimpleNamespace(profile_id="test", user_data_path=str(tmp_path), backup_dir=str(tmp_path / "backups"),
                          game_version="1.7.5041 rev1065")
    obj = object.__new__(API)
    obj.active_context = ctx
    obj.game_log_mgr = GameLogManager(ctx)
    obj._resolve_game_log_scope = lambda: (obj.game_log_mgr, ctx.user_data_path, False, ctx.game_version)
    return obj, player, timing


def test_only_enumerated_game_logs_can_be_read(logs):
    api, path, _ = logs
    for name in ("../Player.log", str(path), "app.log", "History_invalid_Player.log"):
        assert api.performance_timeline("test", name)["status"] == "error"
    assert api.performance_timeline("another", "Player.log")["status"] == "error"
    view = api.performance_timeline("test", "Player.log")["data"]
    assert view["series"]["click"][0][1] == 143
    assert api.performance_context("test", "Player.log", view["session"], -1, 5)["data"]["rows"][0]["line"] == 4
    assert api.performance_context("test", "Player.log", view["session"], -1, 9999)["status"] == "error"
    path.write_text("rotated\n")
    assert api.performance_context("test", "Player.log", view["session"], -1, 5)["status"] == "error"


def test_snapshot_preserves_timing_and_deduplicates(logs):
    api, path, events = logs
    capture_logs(api.active_context)
    capture_logs(api.active_context)
    snap = history_files(api.active_context)
    assert len(snap) == 1
    path.write_text("overwritten\n")
    events.unlink()
    hist = api.performance_timeline("test", snap[0]["name"])["data"]
    assert hist["series"]["click"][0][1] == 143
    assert api.performance_context("test", snap[0]["name"], hist["session"], -1, 5)["data"]["rows"][0]["line"] == 4


def test_sidecar_prunes_with_its_log(logs, monkeypatch):
    api, path, events = logs
    monkeypatch.setattr("backend.managers.game_log_archive._HISTORY_LIMIT", 1)
    capture_logs(api.active_context)
    parent = Path(history_files(api.active_context)[0]["path"]).parent
    path.write_text("next\n")
    import os
    os.utime(path, (path.stat().st_atime, path.stat().st_mtime+3))
    capture_logs(api.active_context)
    assert not parent.exists()
    assert events.exists()


def test_opt_in_no_install_by_default_and_never_edit_original(tmp_path):
    folder = tmp_path / "toolmods" / "RimCrowCompanion"
    (folder / "About").mkdir(parents=True)
    original = folder / "About" / "About.xml"
    contents = b"<ModMetaData><packageId>rimcrow.companion</packageId></ModMetaData>"
    original.write_bytes(contents)
    payload = tmp_path / "build/sampling/RimCrowTiming.dll"
    payload.parent.mkdir(parents=True)
    payload.write_bytes(b"MZ" + b"-" * 4096)
    def call(enabled=None, version="1.7.5041 rev1065", tools=True):
        return configure_sampling(folder.parent, tmp_path, version, tools, enabled)

    assert not call()["enabled"] and not (folder / "1.7").exists()
    assert not call(version="1.6")["available"]
    with pytest.raises(ValueError):
        call(True, "1.6")
    with pytest.raises(ValueError):
        call(True, tools=False)
    assert call(True)["enabled"]
    assert call(True)["enabled"]
    dest = folder / "1.7/Assemblies/RimCrowTiming.dll"
    assert dest.read_bytes() == payload.read_bytes()
    assert original.read_bytes() == contents
    assert not call(False)["enabled"]
    assert not call()["enabled"]
    dest.write_bytes(b"unrelated data")
    with pytest.raises(ValueError):
        call(True)
    assert dest.read_bytes() == b"unrelated data"


def test_unrelated_companion_is_never_altered(tmp_path):
    folder = tmp_path / "RimCrowCompanion"
    (folder / "About").mkdir(parents=True)
    (folder / "About/About.xml").write_text("<ModMetaData><packageId>something.else</packageId></ModMetaData>")
    with pytest.raises(ValueError):
        configure_sampling(tmp_path, tmp_path, "1.7", True, True)
    assert not (folder / "1.7").exists()
