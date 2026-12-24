import os
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

from backend.ai import log_def_evidence as evidence


def test_def_lookup_uses_prelaunch_inventory_only(tmp_path):
    log = tmp_path / "Player.log"
    log.write_text("2026-12-21 23:24:48.839  INFO [Verse] Hello\n", encoding="utf8")
    ctx = SimpleNamespace(game_version="1.7.5041", backup_dir=str(tmp_path))
    snap = tmp_path / "Latest_ModList.rml"
    snap.write_text("<savedModList><meta><gameVersion>1.7.5041</gameVersion></meta>"
                    "<modList><ids><li>test.mod</li><li>ludeon.rimworld</li></ids></modList></savedModList>")
    ts = datetime(2026, 12, 21, 23, 24, 48).timestamp()
    os.utime(snap, (ts-30, ts-30))
    assets = []
    for pid, version, xml in [
        ("test.mod", "1.7", '<ThingDef ParentName="DoorBase"><defName>HKJ_ControlDoor</defName></ThingDef>'),
        ("test.mod", "1.6", '<ThingDef ParentName="DoorBase"><defName>Retired</defName></ThingDef>'),
        ("ludeon.rimworld", "", '<ThingDef Name="DoorBase"/>'),
    ]:
        d = tmp_path / pid / version / "Defs"
        d.mkdir(parents=True)
        (d / "items.xml").write_text(f"<Defs>{xml}</Defs>")
        assets.append(dict(package_id=pid, name=pid, path=str(tmp_path / pid)))
    rows = [{"def_name": n, "parent":"DoorBase"} for n in ("HKJ_ControlDoor", "HKJ_Control", "Retired")]
    with patch.object(evidence, "_inventory", return_value=assets):
        results = evidence.resolve_def_evidence(ctx, log, rows)
        assert list(results) == ["HKJ_ControlDoor"]
        out = results["HKJ_ControlDoor"]
        assert (out["package_id"], out["position"], out["core_position"]) == ("test.mod", 1, 2)
        assert out["parent_in_core"] and str(tmp_path) not in str(out)
        assert not evidence.resolve_def_evidence(ctx, log, [{"def_name":"HKJ_ControlDoor", "parent":"Wrong"}])
        for delta in (8, -7200):
            os.utime(snap, (ts+delta, ts+delta))
            assert not evidence.resolve_def_evidence(ctx, log, rows)
