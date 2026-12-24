from pathlib import Path
from unittest.mock import patch

import pytest

from backend.database.dao import ModMaintenanceDAO
from backend.database.models import ModAsset, db
from backend.managers.mod_trash import ModTrash, mod_trash
from backend.managers.collection_order import resolve_collection_order


def asset(root, wid, pid, store="workshop"):
    path = root / store / wid
    about = path / "About" / "About.xml"
    about.parent.mkdir(parents=True)
    about.write_text(f"<ModMetaData><packageId>{pid}</packageId></ModMetaData>", encoding="utf-8")
    return dict(path=str(path), path_hash=f"hash-{wid}", workshop_id=wid, package_id=pid,
                name=pid, store=store, source="steam" if store == "workshop" else "local")


@pytest.fixture
def trash(tmp_path, monkeypatch):
    monkeypatch.setattr(mod_trash, "root", tmp_path / "data" / "mod_trash")
    db.init(str(tmp_path / "inventory.sqlite"))
    db.connect(reuse_if_open=True)
    db.create_tables([ModAsset])
    yield mod_trash
    db.close()


@pytest.mark.parametrize("store", ["local", "workshop", "self"])
def test_delete_moves_files_and_survives_restart(tmp_path, trash, store):
    row = asset(tmp_path, "123", "mod.a", store)
    ModAsset.create(**row)
    source = Path(row["path"])
    (source / "custom.dat").write_bytes(b"user data")
    result = ModMaintenanceDAO.delete_mods_physically(row["path_hash"])
    assert result["success_count"] == 1
    assert not source.exists()
    assert not ModAsset.select().exists()
    restarted = ModTrash(trash.root)
    item, = restarted.entries()
    assert item["expires_at"] - item["deleted_at"] == 15 * 86400
    assert item["store"] == store
    assert restarted.blocked_paths()
    restarted.restore(item["id"])
    assert not restarted.entries()
    assert (source / "custom.dat").read_bytes() == b"user data"


def test_failure_preserves_original_and_inventory(tmp_path, trash):
    row = asset(tmp_path, "222", "mod.b")
    ModAsset.create(**row)
    with patch("backend.managers.mod_trash.shutil.move", side_effect=PermissionError):
        result = ModMaintenanceDAO.delete_mods_physically(row["path_hash"])
    assert result["success_count"] == 0
    assert Path(row["path"]).is_dir() and ModAsset.select().exists()
    assert not trash.entries()


def test_expire_only_own_files_and_never_overwrite_redownload(tmp_path, trash):
    row = asset(tmp_path, "444", "mod.d")
    trash.put(row)
    item, = trash.entries()
    deadline = item["expires_at"]
    payload = trash.root / "files" / item["id"]
    trash.purge_expired(deadline - 1)
    assert payload.is_dir()
    asset(tmp_path, "444", "mod.d")
    sentinel = Path(row["path"]) / "keep.txt"
    sentinel.write_bytes(b"new")
    with pytest.raises(FileExistsError):
        trash.restore(item["id"])
    assert resolve_collection_order([row], [row]) == []
    with patch("backend.managers.mod_trash.shutil.rmtree", side_effect=PermissionError):
        trash.purge_expired(deadline)
    assert payload.is_dir()
    ModTrash(trash.root).purge_expired(deadline + 1)
    assert not payload.exists()
    assert sentinel.read_bytes() == b"new"
    assert trash.entries()[0]["expired"]
    assert resolve_collection_order([row], [row]) == []
    trash.release(item["id"])
    assert resolve_collection_order([row], [row]) == ["mod.d"]


def test_collection_requires_valid_installed_mod_and_matching_identity(tmp_path, trash):
    a = asset(tmp_path, "1", "Mod.A")
    b = asset(tmp_path, "2", "mod.b", "local")
    c = asset(tmp_path, "3", "mod.c")
    d = asset(tmp_path, "4", "mod.d")
    e = asset(tmp_path, "5", "mod.e")
    f = asset(tmp_path, "6", "mod.f")
    g = asset(tmp_path, "7", "mod.g")
    c["disabled"] = True
    d["state"] = "missing"
    (Path(e["path"]) / "About" / "About.xml").unlink()
    (Path(f["path"]) / "About" / "About.xml").write_text("<NotAMod/>")
    children = [dict(workshop_id="2"), dict(workshop_id="1", package_id="old.stale"),
                a, c, d, e, f, dict(g, item_type="collection"), dict(g, consumer_app_id=123),
                dict(workshop_id="789", package_id="mod.g"), dict(workshop_id="500", package_id="ghost")]
    assert resolve_collection_order(children, [a, b, c, d, e, f, g]) == ["mod.b", "mod.a"]
    assert resolve_collection_order(children, []) == []


def test_collection_preview_separates_disabled_sources_and_coexisting_copies(tmp_path, trash):
    from backend.managers.collection_order import collection_order_report
    steam = asset(tmp_path, "111", "mod.a")
    local = asset(tmp_path, "112", "mod.a", "self")
    local["coexist_workshop_variant"] = steam
    manager = asset(tmp_path, "222", "mod.b", "self")
    disabled = asset(tmp_path, "333", "mod.c")
    removed = asset(tmp_path, "444", "mod.d")
    trash.put(removed)
    children = [steam, manager, disabled, removed, {"workshop_id": "555"}, steam]
    preview = collection_order_report(children, [steam], [local, manager], [disabled])
    assert preview["package_ids"] == ["mod.a"]
    assert preview["skipped"] == [
        {"workshop_id": "222", "reason": "self"},
        {"workshop_id": "333", "reason": "disabled"},
        {"workshop_id": "444", "reason": "trash"},
        {"workshop_id": "555", "reason": "missing"},
        {"workshop_id": "111", "reason": "duplicate"},
    ]
    assert resolve_collection_order(children, [local, manager]) == ["mod.a_steam", "mod.b"]
