"""Legacy migration must never silently import an unrelated load order."""
import os
from datetime import datetime
from types import SimpleNamespace

from backend.managers.launch_recovery import find_launch_recovery


def test_confirmed_reset_recovers_original_tokens_without_writes(tmp_path):
    root = tmp_path / "profile"
    config = root / "Config" / "ModsConfig.xml"
    log = root / "Logs" / "Player.log"
    rml = tmp_path / "backups" / "profile" / "alpha" / "Latest_ModList.rml"
    for p in (config, log, rml):
        p.parent.mkdir(parents=True, exist_ok=True)
    ctx = SimpleNamespace(profile_id="alpha", user_data_path=str(root), mods_config_file=str(config),
                          game_version="1.7.5041 rev1065", backup_dir=str(rml.parent))
    manager = SimpleNamespace(context=ctx, backup_root=ctx.backup_dir)
    config.write_text("<ModsConfigData><version>1.7.5041 rev1065</version>"
                      "<activeMods><li>ludeon.rimworld</li></activeMods></ModsConfigData>")
    stamp = datetime(2026, 12, 21, 23, 27, 9, 330000).timestamp()
    os.utime(config, (stamp, stamp))
    disk = {"active_mods":["ludeon.rimworld"], "modify_time":int(stamp*1000)}
    snapshot = ("<savedModList><meta><gameVersion>1.7.5041 rev1065</gameVersion></meta>"
                "<modList><ids><li>demo.Example_steam</li><li>ludeon.rimworld</li></ids>"
                "</modList></savedModList>")
    rml.write_text(snapshot)
    os.utime(rml, (stamp-166, stamp-166))
    header = "2026-12-21 23:24:48.839  INFO [Verse] Start\n"
    reset = "2026-12-21 23:27:09.313  WARN [Verse] Resetting mods config and trying again.\n"
    log.write_text(header + reset)
    before = config.read_bytes()
    result = find_launch_recovery(manager, disk)
    assert result["confirmed"] is True and result["key"]
    assert result["active_mods"] == ["demo.Example_steam", "ludeon.rimworld"]
    assert find_launch_recovery(manager, disk) == result
    assert find_launch_recovery(manager, {**disk,"active_mods":["another.mod"]}) is None
    assert find_launch_recovery(manager, {**disk,"errors":["broken"]}) is None
    assert find_launch_recovery(manager, {**disk,"modify_time":7}) is None
    ctx.game_version = "1.6"
    assert find_launch_recovery(manager, disk) is None
    ctx.game_version = "1.7.5041 rev1065"
    ctx.backup_dir = str(tmp_path / "beta")
    assert find_launch_recovery(manager, disk) is None
    ctx.backup_dir = str(rml.parent)
    for bogus in [header, header + reset.replace("09.313", "29.313"),
                  header + "INFO quoted text " + reset]:
        log.write_text(bogus)
        assert find_launch_recovery(manager, disk) is None
    log.write_text(header + reset)
    for dt in (-7200, -1, 20):
        os.utime(rml, (stamp+dt, stamp+dt))
        assert find_launch_recovery(manager, disk) is None
    for invalid in ["broken", snapshot.replace("<li>demo.Example_steam</li>", "")]:
        rml.write_text(invalid)
        os.utime(rml, (stamp-166, stamp-166))
        assert find_launch_recovery(manager, disk) is None
    assert config.read_bytes() == before
