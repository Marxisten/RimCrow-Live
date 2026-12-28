"""Coexistence is add-only. Updating existing Steam twins is a separate action."""
from pathlib import Path
from types import SimpleNamespace
import pytest
from backend import api
from backend.managers import mgr_files as files, local_versions as versions
from backend.managers.mgr_files import FileManager


def make(root, folder, pid, version="", body="online", name="Title", disabled=False):
    path = root / folder
    (path / "About").mkdir(parents=True)
    xml = path / "About" / ("About.xml.disabled" if disabled else "About.xml")
    xml.write_text(f"<ModMetaData><name>{name}</name><packageId>{pid}</packageId>"
                   f"<modVersion>{version}</modVersion></ModMetaData>", encoding="utf8")
    (path / "content").write_text(body)
    return dict(path=str(path), path_hash=folder, workshop_id=folder, store='workshop', package_id=pid, name=name)


@pytest.fixture
def job(tmp_path, monkeypatch):
    local = tmp_path / "Mods"
    local.mkdir()
    events = []
    monkeypatch.setattr(files.threading, "Thread", lambda target, **kwargs: SimpleNamespace(start=target))
    monkeypatch.setattr(files.EventBus, "resume", lambda: None)
    monkeypatch.setattr(files.EventBus, "emit_progress", lambda *a, **k: None)
    monkeypatch.setattr(files.EventBus, "emit", lambda name, data: events.append(data) if name == "localize-complete" else None)
    return tmp_path / "Steam", local, events


def test_full_selection_only_fills_missing_even_if_versions_changed_or_unknown(job, monkeypatch):
    steam, local, events = job
    rows = [make(steam, str(i), f"test.{i}", v) for i, v in enumerate(["2", "", "4", "1", "", ""])]
    for i, v in enumerate(["1", "", "4", "1", ""]):
        make(local, f"renamed-{i}", f"TEST.{i}", v, "edited", disabled=i == 3)
    make(local, "second", "test.4")
    monkeypatch.setattr(versions.LocalVersions, "save", lambda *a, **k: pytest.fail("unexpected sync"))
    done = []
    FileManager.localize_workshop_mods([*rows, rows[-1]], str(local), pin_created=done.append)
    assert done == [{"test.5"}]
    assert events[-1]["success_count"] == 1
    assert events[-1]["skipped_count"] == 6
    assert (local / "5" / "content").read_text() == "online"
    assert all((local / f"renamed-{i}" / "content").read_text() == "edited" for i in range(5))
    assert not (local / "4").exists()
    events.clear()
    result = FileManager.localize_workshop_mods(rows, str(local))
    assert result["skipped_count"] == len(rows) and not events
    assert not FileManager.localization_busy()


@pytest.mark.parametrize("old,new", [("", ""), ("1", ""), ("", "2"), ("1", "2")])
def test_deliberate_update_rebuilds_only_one_unlocked_install_and_keeps_backup(job, old, new):
    steam, local, events = job
    source = make(steam, "10", "test.mod", new)
    make(local, "chosen", "test.mod", old, "old")
    target = local / "chosen"
    (target / "obsolete.xml").write_text("old")
    rows = [source, make(steam, "11", "other.mod")]
    FileManager.localize_workshop_mods(rows, str(local), update_existing=True)
    assert events[-1]["success_count"] == 1 and events[-1]["skipped_count"] == 1
    assert (target / "content").read_text() == "online"
    assert not (target / "obsolete.xml").exists() and not (local / "11").exists()
    archive = versions.LocalVersions(target, "test.mod").snapshots
    assert any((d / "obsolete.xml").exists() for d in archive.iterdir() if d.is_dir())


def test_explicit_update_skips_declared_equal_versions_without_hashing_and_bad_matches(job, monkeypatch):
    steam, local, events = job
    sources = [make(steam, str(i), f"test.{i}", "2") for i in range(4)]
    make(local, "current", "test.0", " 2 ", "edited")
    make(local, "disabled", "test.1", "1", disabled=True)
    make(local, "other", "test.2", "1", name="Other title")
    make(local, "a", "test.3", "1")
    make(local, "b", "test.3", "0")
    monkeypatch.setattr(versions, "_digest", lambda *a, **k: pytest.fail("should not hash"))
    result = FileManager.localize_workshop_mods(sources, str(local), update_existing=True)
    assert result["skipped_count"] == 4 and not events
    assert (local / "current/content").read_text() == "edited"
    assert not (local.parent / ".Mods.RimCrowVersions").exists()


def test_locked_mod_is_skipped_without_aborting_a_mixed_batch(job, monkeypatch):
    steam, local, events = job
    rows = [make(steam, "10", "locked.mod"), make(steam, "20", "fresh.mod")]
    app = api.API.__new__(api.API)
    app.active_context = SimpleNamespace(local_mods_path=str(local))
    app.load_order_mgr = SimpleNamespace(workshop_pin_candidates=lambda *a: set())
    monkeypatch.setattr(api.ModDAO, "get_localizable_assets", lambda *a: rows)
    monkeypatch.setattr(api.ModDAO, "get_profile_mods", lambda *a: rows)
    monkeypatch.setattr(api.version_locks, "read_locks", lambda *a: {"locked.mod": {}})
    res = app.localize_workshop_mods(["10", "20"])
    assert res["status"] == "success"
    assert events[-1]["success_count"] == events[-1]["skipped_count"] == 1
    assert not (local / "10").exists() and (local / "20").exists()


def test_equal_unversioned_files_do_not_create_marker_or_snapshot(job):
    steam, local, events = job
    source = make(steam, "10", "test.mod")
    make(local, "kept", "test.mod")
    FileManager.localize_workshop_mods([source], str(local), update_existing=True)
    assert events[-1]["success_count"] == 0 and events[-1]["skipped_count"] == 1
    assert events[-1]["success_paths"] == []
    assert not (local.parent / ".Mods.RimCrowVersions").exists()


def test_launch_and_steam_retry_wait_for_in_progress_local_copy(monkeypatch):
    app = api.API.__new__(api.API)
    monkeypatch.setattr(FileManager, "localization_busy", lambda: True)
    app._existing_launch_response = lambda: pytest.fail("must not prepare the launch while replacing files")
    assert app.game_launch.__wrapped__(app, "here")["status"] == "error"
    retry = api.LaunchWarningAction.RETRY_STEAM_URL.value
    assert app.game_launch_resolve_warning.__wrapped__(app, "here", retry)["status"] == "error"


def test_refresh_cannot_touch_a_copy_pinned_by_another_profile(job):
    steam, local, events = job
    source = make(steam, "10", "test.locked", "v2")
    make(local, "chosen", "test.locked", "v1", "old content")
    v = versions.LocalVersions(local / "chosen", "test.locked")
    v.prepare()
    (v.folder / 'pin-other.lock').write_text('other')
    result = FileManager.localize_workshop_mods([source], str(local), update_existing=True)
    assert result["skipped_count"] == 1 and not events
    assert (local / "chosen/content").read_text() == "old content"
