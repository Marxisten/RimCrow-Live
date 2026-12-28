from unittest.mock import patch

from peewee import SqliteDatabase

from backend.database.dao import ModDAO
from backend.database.models import ModAsset


def test_rescan_refreshes_metadata_but_preserves_activation_and_movement():
    db = SqliteDatabase(":memory:")
    row = dict(package_id="mod.example", path_hash="example", name="Original", path="Mods/Example")
    with db.bind_ctx([ModAsset], bind_refs=False, bind_backrefs=False), db, patch("backend.database.dao.db", db):
        db.create_tables([ModAsset])
        ModDAO.batch_upsert_mods([row])
        ModDAO.batch_update_mods([dict(path_hash="example", last_active_time=901, last_moved_time=925)])
        for explicit in (False, True):
            scan = dict(row, name="Updated")
            if explicit:
                scan.update(last_active_time=0, last_moved_time=0)
            ModDAO.batch_upsert_mods([scan])
            entry = ModAsset.get_by_id("example")
            assert entry.name == "Updated"
            assert (entry.last_active_time, entry.last_moved_time) == (901, 925)
