"""Version locking must never experiment on a live game or on Workshop files."""
import threading
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import pytest

from backend.managers import mgr_profile
from backend.managers.mgr_load_order import LoadOrderManager
from backend.managers.mgr_platform_order import PlatformLoadOrderManager
from backend.managers.mgr_profile import ProfileContext
from backend.managers.local_versions import LocalVersions
from backend.managers.version_locks import VersionPlan, read_locks, version_history, LockError

CORE = "ludeon.rimworld"


def make(path, pid, data, version="", dep=""):
    (path / "About").mkdir(parents=True, exist_ok=True)
    needs = f"<modDependencies><li><packageId>{dep}</packageId></li></modDependencies>" if dep else ""
    (path / "About/About.xml").write_text(f"<ModMetaData><packageId>{pid}</packageId><name>{pid}</name><modVersion>{version}</modVersion>{needs}</ModMetaData>", encoding="utf8")
    (path / "stuff").write_text(data)
    return dict(package_id=pid, path=str(path), name=pid, store="workshop" if path.parent.name=="Workshop" else "local",
                workshop_id=path.name, path_hash=path.name, source="workshop")


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setattr(mgr_profile,"BACKUP_DIR",tmp_path/"backups")
    monkeypatch.setattr(mgr_profile,"DATA_DIR",tmp_path/"data")
    monkeypatch.setattr(LoadOrderManager,"_enrich_mod_entries",lambda self,entries:entries)
    game=tmp_path/"game"
    store=tmp_path/"Workshop"
    user=tmp_path/"user"
    game.mkdir()
    user.mkdir()
    ctx=ProfileContext("default","1.7.5041",str(game),str(user),True,False,False)
    ctx.ensure_directories()
    slot=Path(ctx.local_mods_path)/"custom"
    online=make(store/"101","test.a","new")
    other=make(store/"102","test.b","second","1")
    local=make(slot,"test.a","old")
    local["coexist_workshop_variant"]=online
    local["is_coexistence"]=True
    mgr=PlatformLoadOrderManager(ctx)
    ids=[CORE,"test.a_steam","test.b"]
    mgr.save_active_mods(ids)
    xml=Path(ctx.mods_config_file)
    xml.write_text("<ModsConfigData><activeMods><li>ludeon.rimworld</li></activeMods></ModsConfigData>")
    mods=[local,other]
    def plan(action,pids=("test.a",),**kw):
        return VersionPlan(mgr,store,mods,action,list(pids),mgr.read_active_mods()["active_mods"],**kw)
    return SimpleNamespace(**locals())


def test_lock_uses_selected_bytes_and_preserves_both_columns_and_xml(lab):
    before=lab.xml.read_bytes()
    plan=lab.plan("lock",["test.a","test.b"])
    assert len(plan.inspect())==2
    assert (lab.slot/"stuff").read_text()=="old"
    assert not (lab.slot.parent/"102").exists()
    assert plan.apply()==2
    assert lab.xml.read_bytes()==before
    assert (lab.slot/"stuff").read_text()=="new"
    assert (lab.store/"101/stuff").read_text()=="new"
    assert (lab.slot.parent/"102/stuff").read_text()=="second"
    for col in ["./meta/modIds/li","./modList/ids/li"]:
        assert [x.text for x in ET.parse(lab.mgr.platform_path).findall(col)]==[CORE,"test.a","test.b"]
    assert set(read_locks(lab.mgr))=={"test.a","test.b"}
    lab.mgr.save_active_mods(["test.b",CORE,"test.a"])
    assert len(read_locks(lab.mgr))==2
    (lab.store/"101/stuff").write_text("steam-newer")
    assert lab.mgr.sync_to_game()
    assert [i.text for i in ET.parse(lab.xml).findall("./activeMods/li")]==["test.b",CORE,"test.a"]
    assert (lab.slot/"stuff").read_text()=="new"


def run(plan):
    plan.inspect()
    return plan.apply()


def test_selected_local_stays_local_and_missing_version_history_works(lab):
    lab.mgr.save_active_mods([CORE,"test.a","test.b"])
    assert run(lab.plan("lock"))==1
    assert (lab.slot/"stuff").read_text()=="old"
    assert run(lab.plan("stable"))==1
    assert run(lab.plan("update"))==1
    assert (lab.slot/"stuff").read_text()=="new"
    make(lab.store/"101","test.a","newer","1")
    assert run(lab.plan("update"))==1
    assert (lab.slot/"stuff").read_text()=="newer"
    assert run(lab.plan("rollback"))==1
    assert (lab.slot/"stuff").read_text()=="new"
    assert run(lab.plan("restore"))==1
    assert (lab.slot/"stuff").read_text()=="old"
    history=version_history(lab.mgr,"test.a",lab.mods)
    assert len(history)>=3
    assert run(lab.plan("unlock"))==1
    assert not read_locks(lab.mgr)
    assert lab.mgr.read_active_mods()["active_mods"]==[CORE,"test.a","test.b"]
    assert (lab.slot/"stuff").read_text()=="old"


def test_different_or_unversioned_regular_localization_keeps_a_real_old_copy(lab):
    lib=LocalVersions(lab.slot,"test.a")
    assert lib.save(lab.store/"101")
    assert len(version_history(lab.mgr,"test.a",lab.mods))>=1
    assert (lab.slot/"stuff").read_text()=="new"


def test_dependency_and_change_preview(lab):
    run(lab.plan("lock"))
    make(lab.store/"101","test.a","needs gun","1","new.guns")
    plan=lab.plan("update")
    row=plan.inspect()[0]
    assert row["added"]==row["missing"]==["new.guns"]
    assert not row["eligible"]
    assert (lab.slot/"stuff").read_text()=="new"
    make(lab.store/"101","test.a","latest","1","test.b")
    plan=lab.plan("update")
    row=plan.inspect()[0]
    assert row["added"]==["test.b"] and row["eligible"]
    (lab.store/"101/stuff").write_text("changed since preview")
    with pytest.raises((LockError,ValueError)):plan.apply()
    assert (lab.slot/"stuff").read_text()=="new"


def test_hash_protection_and_repair_no_steam_fallback(lab):
    run(lab.plan("lock"))
    with pytest.raises(LockError):
        lab.mgr.save_active_mods(lab.ids)
    (lab.slot/"About/About.xml").write_text("<ModMetaData><packageId>wrong</packageId></ModMetaData>")
    with pytest.raises(LockError):lab.mgr.sync_to_game()
    assert [x.text for x in ET.parse(lab.xml).findall("./activeMods/li")]==[CORE]
    make(lab.slot,"test.a","local edit")
    assert lab.plan("check").inspect()[0]["state"]=="drift"
    assert run(lab.plan("repair"))==1
    assert (lab.slot/"stuff").read_text()=="new"
    make(lab.store/"101","test.a","unapproved")
    with pytest.raises(ValueError):LocalVersions(lab.slot,"test.a").save(lab.store/"101")


def test_cancel_stale_and_failed_refresh_are_atomic(lab):
    original=lab.mgr.platform_path.read_bytes()
    cancel=threading.Event()
    plan=lab.plan("lock",cancel=cancel)
    plan.inspect()
    cancel.set()
    with pytest.raises(InterruptedError):plan.apply()
    def fail(_paths):raise OSError("scan failed")
    plan=lab.plan("lock",["test.a","test.b"],refresh=fail)
    plan.inspect()
    with pytest.raises(OSError):plan.apply()
    assert (lab.slot/"stuff").read_text()=="old"
    assert not (lab.slot.parent/"102").exists()
    assert lab.mgr.platform_path.read_bytes()==original
    assert not read_locks(lab.mgr)
    plan=lab.plan("lock")
    plan.inspect()
    lab.mgr.save_active_mods(lab.ids[::-1])
    with pytest.raises(LockError):plan.apply()
    assert (lab.slot/"stuff").read_text()=="old"


def test_rejects_wrong_source_and_unsafe_requests(lab,tmp_path):
    with pytest.raises(LockError):lab.plan("lock",["not.enabled"]).inspect()
    with pytest.raises(LockError):lab.plan("history",target="../unsafe").inspect()
    lab.online["path"]=str(tmp_path/"bad")
    plan=lab.plan("lock")
    assert not plan.inspect()[0]["eligible"]
    assert not read_locks(lab.mgr)


def test_complete_check_detects_archive_corruption(lab):
    run(lab.plan("lock"))
    rec = read_locks(lab.mgr)["test.a"]
    snapshot = LocalVersions(lab.slot, "test.a").snapshots / rec["digest"]
    (snapshot / "stuff").write_text("damaged")
    row = lab.plan("check").inspect()[0]
    assert row["state"] == "invalid" and "快照" in row["message"]
    assert (lab.slot / "stuff").read_text() == "new"


def test_missing_both_sources_remains_visible_and_repairable(lab):
    import shutil
    from backend.managers.version_locks import annotate
    run(lab.plan("lock"))
    shutil.rmtree(lab.slot)
    lab.mods.clear()
    active = lab.mgr.read_active_mods()["active_mods"]
    visible = []
    annotate(lab.mgr, visible, lab.store, active)
    assert len(visible) == 1 and visible[0]["version_lock"]["missing"] and visible[0]["isMissing"]
    with pytest.raises(LockError):
        lab.mgr.sync_to_game()
    assert run(lab.plan("repair")) == 1
    assert (lab.slot / "stuff").read_text() == "new"
    assert lab.mgr.sync_to_game()


def test_unlock_steam_and_guard_active_pin_from_separate_profile(lab):
    import shutil
    run(lab.plan("lock"))
    foreign = lab.mgr.platform_path.with_name("Other.rml")
    shutil.copyfile(lab.mgr.platform_path, foreign)
    manager = SimpleNamespace(platform_path=foreign, context=lab.ctx)
    active = lab.mgr.read_active_mods()["active_mods"]
    p = VersionPlan(manager, lab.store, lab.mods, "update", ["test.a"], active)
    assert not p.inspect()[0]["eligible"]
    assert lab.mgr.pin_workshop_sources({"test.a"}) == 0
    assert run(lab.plan("steam")) == 1
    assert not read_locks(lab.mgr)
    assert lab.mgr.read_active_mods()["active_mods"] == lab.ids
    assert (lab.slot / "stuff").read_text() == "new"


def test_history_only_selected_and_unversioned_file_preserved(lab):
    run(lab.plan("lock"))
    first = read_locks(lab.mgr)["test.a"]
    assert run(lab.plan("history", target=first["previous"])) == 1
    assert (lab.slot / "stuff").read_text() == "old"
    restored = read_locks(lab.mgr)["test.a"]
    assert restored["previous"] == first["digest"] and restored["different"] == "1"
    assert run(lab.plan("rollback")) == 1
    assert read_locks(lab.mgr)["test.a"]["different"] == "0"


def test_changed_workshop_does_not_replace_local_pin_on_launch(lab):
    run(lab.plan("lock"))
    (lab.store / "101/stuff").write_text("later")
    assert lab.mgr.sync_to_game()
    assert (lab.slot / "stuff").read_text() == "new"
    assert lab.plan("check").inspect()[0]["state"] == "update"
    assert (lab.slot / "stuff").read_text() == "new"


def test_database_commit_failure_restores_platform_and_all_slots(lab):
    from contextlib import contextmanager
    original = lab.mgr.platform_path.read_bytes()
    p = lab.plan("lock", ["test.a", "test.b"])
    p.inspect()
    @contextmanager
    def fail_at_commit():
        yield
        assert read_locks(lab.mgr)
        raise OSError("commit failed")
    with pytest.raises(OSError, match="commit failed"):
        p.apply(commit_scope=fail_at_commit)
    assert lab.mgr.platform_path.read_bytes() == original
    assert (lab.slot / "stuff").read_text() == "old"
    assert not (lab.slot.parent / "102").exists()
    assert not list(LocalVersions(lab.slot, "test.a").folder.glob("pin-*.lock"))


def test_disk_budget_partial_batch_and_insufficient_space(lab, monkeypatch):
    import shutil
    p = lab.plan("lock", ["test.a", "test.b"])
    a, b = p.inspect()
    assert a["extraBytes"] > b["extraBytes"] > 0
    old = lab.mgr.platform_path.read_bytes()
    monkeypatch.setattr(shutil, "disk_usage", lambda path: SimpleNamespace(free=0))
    with pytest.raises(LockError, match="空间"):
        p.apply(["test.b"])
    assert old == lab.mgr.platform_path.read_bytes()
    assert not (lab.slot.parent / "102").exists()
    assert not LocalVersions(lab.slot, "test.a").folder.exists()
    monkeypatch.setattr(shutil, "disk_usage", lambda path: SimpleNamespace(free=10**9))
    p = lab.plan("lock", ["test.a", "test.b"])
    p.inspect()
    assert p.apply(["test.b"]) == 1
    assert (lab.slot / "stuff").read_text() == "old"
    assert set(read_locks(lab.mgr)) == {"test.b"}
    assert lab.mgr.read_active_mods()["active_mods"] == lab.ids


def test_late_local_edit_and_failed_backup_preserve_files(lab, monkeypatch):
    p = lab.plan("lock", ["test.a", "test.b"])
    p.inspect()
    original = p._prepare
    def edit(item):
        original(item)
        if item["lib"].pid == "test.b":
            (lab.slot / "stuff").write_text("edited while copying another mod")
    monkeypatch.setattr(p, "_prepare", edit)
    with pytest.raises(LockError): p.apply()
    assert (lab.slot / "stuff").read_text().startswith("edited")
    assert not read_locks(lab.mgr)
    monkeypatch.setattr(lab.mgr, "_create_backup", lambda path: False)
    with pytest.raises(LockError, match="备份"):
        run(lab.plan("lock"))
    assert not read_locks(lab.mgr)
    assert (lab.slot / "stuff").read_text().startswith("edited")


def test_workshop_manifest_notices_and_versioned_dependencies(lab):
    from backend.managers.version_locks import annotate
    # Use an isolated Workshop layout without writing to any shared temp parent.
    folder = lab.game / "steam/workshop/content/294100"
    online = make(folder / "101", "test.a", "new")
    online["store"] = "workshop"
    lab.local["coexist_workshop_variant"] = online
    acf = folder.parent.parent / "appworkshop_294100.acf"
    def write_manifest(revision):
        import vdf
        acf.write_text(vdf.dumps({"AppWorkshop": {"WorkshopItemsInstalled": {"101": {"manifest": revision}}}}))
    write_manifest("111")
    def plan(op):
        return VersionPlan(lab.mgr, folder, lab.mods, op, ["test.a"], lab.mgr.read_active_mods()["active_mods"])
    run(plan("lock"))
    annotate(lab.mgr, lab.mods, folder)
    assert not lab.local["version_lock"]["update"]
    write_manifest("222")
    annotate(lab.mgr, lab.mods, folder)
    assert lab.local["version_lock"]["update"]
    about = folder / "101/About/About.xml"
    about.write_text(about.read_text().replace("</ModMetaData>", """
      <modDependenciesByVersion>
        <v1.6><li><packageId>old.need</packageId></li></v1.6>
        <v1.7><li><packageId>new.need</packageId></li></v1.7>
      </modDependenciesByVersion></ModMetaData>"""))
    row = plan("update").inspect()[0]
    assert row["missing"] == ["new.need"] and not row["eligible"]


def test_dll_overlap(lab):
    make(lab.store / "101", "test.a", "new", "2", "test.b")
    for folder in [lab.slot, lab.store / "102"]:
        (folder / "LoadFolders.xml").write_text(
            '<loadFolders><v1.7><li>1.7</li><li IfModActive="optional">1.7/CE</li></v1.7></loadFolders>')
        for sub in ["1.7", "1.6", "1.7/CE"]:
            assemblies = folder / sub / "Assemblies"
            assemblies.mkdir(parents=True)
            name = {"1.7":"Shared.dll", "1.6":"Old.dll", "1.7/CE":"CE.dll"}[sub]
            (assemblies / name).write_bytes(b"test only")
    run(lab.plan("lock"))
    row = lab.plan("rollback").inspect()[0]
    assert row["removed"] == ["test.b"]
    assert row["overlap"] == [{"id":"test.b", "files":["Shared.dll"]}]
    assert row["eligible"] and (lab.slot / "stuff").read_text() == "new"


def test_api_jobs_use_real_scanner_save_and_rescan(lab, tmp_path, monkeypatch):
    import time
    from backend import api
    from backend.database.models import db
    from backend.database.runtime import all_models
    from backend.database.dao import ModDAO
    from backend.scanner.mod_scanner import ModScanner
    from backend.managers.version_jobs import VersionJobs
    from backend.managers.version_locks import annotate
    from backend.settings import settings
    old_db, was_open = db.database, not db.is_closed()
    if was_open: db.close()
    db.init(str(tmp_path / "lab.db"))
    try:
        db.connect()
        db.create_tables(all_models, safe=True)
        monkeypatch.setattr(api, "version_jobs", VersionJobs())
        monkeypatch.setattr(settings.config, "workshop_mods_path", str(lab.store))
        scanner = ModScanner(lab.ctx)
        bridge = api.API.__new__(api.API)
        bridge.active_context, bridge.load_order_mgr, bridge.scanner = lab.ctx, lab.mgr, scanner
        bridge.game_monitor = SimpleNamespace(is_game_running=False)
        bridge._get_runtime_session_data = lambda: {"state": "idle"}
        data = [scanner._process_single_mod(str(path), False, {}, None, forced_update=True)
                for path in [lab.slot, lab.store / "101", lab.store / "102"]]
        assert [d["store"] for d in data] == ["local", "workshop", "workshop"]
        ModDAO.batch_upsert_mods(data)
        def wait(token):
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                status = bridge.mod_version_status(token)["data"]
                if status["stage"] not in ("applying", "preparing"):
                    return status
                time.sleep(.015)
            pytest.fail("version job timed out")
        bridge.game_monitor.is_game_running = True
        assert bridge.mod_version_preview("default", lab.ids, ["test.a"], "lock")["status"] != "success"
        bridge.game_monitor.is_game_running = False
        req = bridge.mod_version_preview("default", lab.ids, ["test.a", "test.b"], "lock")
        token = req["data"]["token"]
        preview = wait(token)
        assert preview["stage"] == "ready" and all(r["eligible"] for r in preview["result"]), preview
        assert bridge.mod_version_apply(token, ["test.a", "test.b"])["status"] == "success"
        out = wait(token)
        assert out["stage"] == "done" and out["result"] == 2, out
        rows = ModDAO.get_profile_mods(lab.ctx)
        annotate(lab.mgr, rows, lab.store)
        assert len(rows) == 2 and all(r.get("version_lock") and r["store"] == "local" for r in rows)
        assert lab.mgr.read_active_mods()["active_mods"] == [CORE, "test.a", "test.b"]
        assert (lab.store / "101/stuff").read_text() == "new"
        assert ET.parse(lab.xml).findall("./activeMods/li")[0].text == CORE
    finally:
        if not db.is_closed(): db.close()
        db.init(old_db)
        if was_open: db.connect()
