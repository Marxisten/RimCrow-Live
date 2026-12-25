import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from backend.managers.startup_impact import read_report
from backend.managers.startup_profile import compare_runs, read_startup

ZERO = 621355968000000000
DAY = 1798156800


def report(folder, name, start, rows, *, loading=10000, early=2300, menu=14000, hooks=False):
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    mods = "".join(f"""<li><modName>Example</modName><modPackageId>{owner}</modPackageId>
        <metrics><keys><li>ApplyPatches</li><li>LoadModXml</li></keys>
        <values><li>{ms}</li><li>1</li></values></metrics><totalImpact>{ms+1}</totalImpact>
        <offThreadTotalImpact>7777</offThreadTotalImpact></li>""" for owner, ms in rows)
    ticks = ZERO + (start*1000+early+loading)*10000
    path.write_text(f"""<StartupImpactSession><sessionData><loadingTime>{loading}</loadingTime>
        <earlyLaunchTime>{early}</earlyLaunchTime><savedAtUtcTicks>{ticks}</savedAtUtcTicks>
        <timeToMenu>{menu}</timeToMenu><totalImpact>777</totalImpact><modsLoaded>{len(rows)}</modsLoaded>
        <stageTimings><li><stage>ApplyPatches</stage><wallMs>320</wallMs><attributedMs>178</attributedMs></li></stageTimings>
        <harmonyHooksTimed>{hooks}</harmonyHooksTimed><mods>{mods}</mods></sessionData></StartupImpactSession>""",encoding="utf8")
    return path


def run(start, ids, changed=""):
    return dict(date=start-42, ids=ids.split(), files={i:["dir", "1.0", "8" if changed==i else "5", "9", ""]
                                                     for i in ids.split()})


def log(root, name, start, gap, *, menu=True):
    path = root / "Logs" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    def d(n):
        return datetime.fromtimestamp(start+n, timezone.utc).strftime("%Y-%m-%d %H:%M:%S.000")
    def missing(n):
        return (d(n)+" ERROR [Verse] Could not resolve cross-reference: No RimWorld.SkillDef named li found to give to RimWorld.SkillGain\n"
                "Possible Matches:\n[Source: Not proof]\n[File: D:\\secret\\workshop\\content\\294100\\123456\\HeroTraits.xml]\n")
    entries = (f"=== Waylith log ===\nStarted:   {d(0)} +00:00\n" +
               2* (f"{d(3)} ERROR [Verse] Exception loading def from file HeroTraits.xml: foo\n"
               "   at RimWorld.SkillGain.LoadDataFromXmlCustom(XmlNode xmlRoot)\n")
               + missing(4) + missing(4+gap)
               + d(6+gap)+"  INFO [Verse] [XML Extensions] 24976 total patch operations run in 478207ms, 27 failed\n")
    if menu:
        entries += d(14+gap)+"  INFO [Verse] [WPP] [초기화] 메인 메뉴에서 준비를 마쳤다\n"+missing(16+gap)
    path.write_text(entries, encoding="utf8")
    return path


def test_real_scribe_shape_ms_no_double_count_for_threads(tmp_path):
    path = report(tmp_path, "StartupImpactData.xml",DAY,[("mod.a",120),("mod.b",175)])
    value = read_report(path)
    assert value["started"] == DAY*1000
    assert value["elapsed_ms"] == 16300 and value["menu_ms"] == 14000
    assert value["base_ms"] == 777
    assert value["mods"][1]["ms"] == 176 and value["mods"][1]["worker_ms"] == 7777
    assert value["mods"][1]["steps"] == [["ApplyPatches",175],["LoadModXml",1]]
    assert value["stages"] == [{"name":"ApplyPatches","ms":320,"attributed":178}]


def test_history_dedup_and_previous_time_by_package_not_position(tmp_path):
    path = report(tmp_path,"StartupImpactData.xml",DAY,[("B.Example",100),("a.example",80),("new.mod",90)])
    report(tmp_path,"StartupImpactSessions/old.xml",DAY-3600,[("A.Example",90),("b.example",78),("gone.mod",24)])
    (tmp_path/"StartupImpactSessions/also.xml").write_bytes(path.read_bytes())
    (tmp_path/"StartupImpactSessions/index.xml").write_text("<sessionIndex/>")
    view = read_startup(tmp_path)
    assert len(view["history"]) == 2
    rows = {row["owner"]:row for row in view["rows"]}
    assert rows["b.example"]["history_ms"] == [101,79]
    assert rows["b.example"]["delta_ms"] == 22 and rows["a.example"]["delta_ms"] == -10
    assert rows["new.mod"]["added"] and rows["new.mod"]["delta_ms"] is None
    assert rows["gone.mod"]["removed"] and rows["gone.mod"]["ms"] is None
    assert view["current"]["elapsed_ms"] == 16300 and view["comparable"]
    prior = read_startup(tmp_path, session=view["previous"]["id"])
    assert prior["previous"] is None
    with pytest.raises(ValueError):
        read_startup(tmp_path, session="../../Player.log")


def test_unsupported_or_broken_reports_never_become_zeroes(tmp_path):
    path = report(tmp_path,"StartupImpactData.xml",DAY,[("a.example",80)])
    original = path.read_text()
    for xml in ["<xml/>","<bad",original.replace("81</totalImpact>","NaN</totalImpact>"),
                '<!DOCTYPE x [<!ENTITY z SYSTEM "file:///local">]>'+original]:
        path.write_text(xml)
        assert read_startup(tmp_path)["current"] is None
        assert read_startup(tmp_path)["skipped"] == 1


def test_lis_moves_only_real_move_and_distinguishes_metadata_from_source():
    now = run(DAY,"a b new f c d e_steam",changed="b")
    old = run(DAY-3600,"a b c d e f gone")
    changes = compare_runs(now, old)
    assert [r["owner"] for r in changes if r["moved"]] == ["f"]
    assert [r["owner"] for r in changes if r["changed"]] == ["b"]
    assert [r["owner"] for r in changes if r["source"]] == ["e"]
    assert [r["owner"] for r in changes if r["added"]] == ["new"]
    assert [r["owner"] for r in changes if r["removed"]] == ["gone"]


def test_previous_and_current_logs_only_are_time_windows_not_per_mod(tmp_path):
    log(tmp_path,"Player.log",DAY,240)
    prev = log(tmp_path,"Player-prev.log",DAY-3600,40)
    views = read_startup(tmp_path, [run(DAY,"a b c"),run(DAY-3600,"a b")], [prev])
    assert len(views["history"]) == 2
    assert views["current"]["elapsed_ms"] == 254000
    assert views["current"]["signals"]["patch_ms"] == 478207
    assert views["current"]["signals"]["patch_failed"] == 27
    assert views["current"]["signals"]["repeat"]["count"] == 2
    assert views["current"]["signals"]["repeat"]["files"] == 1
    assert views["current"]["signals"]["repeat"]["span_ms"] == 240000
    assert views["current"]["signals"]["repeat"]["xml"] == "HeroTraits.xml"
    assert all(r["ms"] is None for r in views["rows"])
    assert [r["owner"] for r in views["rows"] if r["added"]] == ["c"]
    assert "secret" not in json.dumps(views)


def test_no_fake_menu_on_crash_no_mixing_unrelated_lists(tmp_path):
    log(tmp_path,"Player.log",DAY,240,menu=False)
    log(tmp_path,"Player-prev.log",DAY-3600,40)
    result = read_startup(tmp_path,[run(DAY-9400,"a b c")])
    assert result["current"]["elapsed_ms"] is None
    assert result["rows"] == [] and not result["comparable"]
    assert result["previous"]["elapsed_ms"] == 54000


def test_merge_matching_log_and_report_preserves_both_clocks_and_avoids_false_delta(tmp_path):
    report(tmp_path,"StartupImpactData.xml",DAY,[("a.b",80)])
    log(tmp_path,"Player.log",DAY,240)
    log(tmp_path,"Player-prev.log",DAY-3600,40)
    v = read_startup(tmp_path,[run(DAY,"a.b"),run(DAY-3600,"a.b")])
    assert len(v["history"])==2 and not v["comparable"]
    assert v["current"]["elapsed_ms"] == 16300 and v["current"]["signals"]["ready_ms"] == 254000
    assert v["rows"][0]["delta_ms"] is None


def test_hook_timing_changes_and_incomplete_history(tmp_path):
    report(tmp_path,"StartupImpactData.xml",DAY,[("a.b",80)],hooks=True)
    report(tmp_path,"StartupImpactSessions/old.xml",DAY-3600,[("a.b",100)])
    v=read_startup(tmp_path)
    assert not v["comparable"] and v["rows"][0]["delta_ms"] is None
    assert not v["rows"][0]["added"]


def test_missing_or_mismatched_manifest_cannot_assign_time_to_unrelated_mod(tmp_path):
    report(tmp_path,"StartupImpactData.xml",DAY,[("a.b",80)])
    v=read_startup(tmp_path,[run(DAY,"wrong.mod")])
    assert [r["owner"] for r in v["rows"]]==["a.b"]
    assert not v["rows"][0]["added"]
    assert v["rows"][0]["ms"] == 81
    assert v["current"]["manifest"] is False


def test_file_candidates_and_unmatched_xml_failures_dont_assign_a_mod(tmp_path):
    path = log(tmp_path, "Player.log", DAY, 90)
    path.write_text(path.read_text(encoding="utf8").replace("HeroTraits.xml","other.xml",1), encoding="utf8")
    summary = read_startup(tmp_path)
    assert not summary["current"]["signals"]["repeat"]["xml"]
    assert not summary["rows"]


def test_recent_errors_link_by_exact_ids_and_changed_assembly_only(tmp_path):
    from backend.managers.startup_profile import add_evidence
    path = log(tmp_path,"Player.log",DAY,50)
    payload = ("2026-12-25 08:00:04.000 ERROR [Verse] Error in static constructor of NewAddon.Patch: bad\n"
               "2026-12-25 08:00:04.000 ERROR [Verse] [Existing] Patch operation Remove failed\n"
               "file: D:\\steam\\workshop\\content\\294100\\123457\\Patches\\Update.xml\n")
    clock = datetime.fromtimestamp(DAY+4, timezone.utc).strftime("%Y-%m-%d %H:%M:%S.000")
    path.write_text(path.read_text(encoding="utf8").replace(clock+" ERROR",payload.replace("2026-12-25 08:00:04.000",clock)+clock+" ERROR",1),encoding="utf8")
    log(tmp_path,"Player-prev.log",DAY-3600,20)
    view=read_startup(tmp_path,[run(DAY,"xml mod.new patch"),run(DAY-3600,"xml patch")])
    root = tmp_path/"mod"
    d = root/"1.6/Compat/Assemblies"
    d.mkdir(parents=True)
    (d/"NewAddon.dll").write_bytes(b"metadata only")
    (root/"LoadFolders.xml").write_text("<loadFolders><v1.6><li>1.6/Compat</li></v1.6></loadFolders>")
    add_evidence(view,[dict(package_id="xml",workshop_id="123456",path=""),
                       dict(package_id="patch",workshop_id="123457",path=""),
                       dict(package_id="mod.new",path=str(root))])
    codes={r["owner"]:r["issues"][0]["kind"] for r in view["rows"]}
    assert codes=={"xml":"xml","patch":"patch","mod.new":"assembly"}
    assert "D:" not in json.dumps(view)


def test_select_non_adjacent_baseline_and_trend_is_by_actual_start_time(tmp_path):
    log(tmp_path,"Player.log",DAY,70)
    log(tmp_path,"Player-prev.log",DAY-3600,20)
    archived = log(tmp_path,"archive.log",DAY-7200,30)
    first = read_startup(tmp_path,archives=[archived])
    assert [s["elapsed_ms"] for s in first["history"]] == [84000,34000,44000]
    selected = read_startup(tmp_path, archives=[archived], baseline=first["history"][-1]["id"])
    assert selected["previous"]["elapsed_ms"]==44000
    with pytest.raises(ValueError):
        read_startup(tmp_path,archives=[archived],baseline=first["current"]["id"])


def test_silent_view_refuses_previous_session_and_returns_only_top_three(tmp_path):
    from backend.managers.startup_impact import idle_progress
    rows = [("a.first",130),("a.second",198),("a.third",321),("a.last",12)]
    report(tmp_path,"StartupImpactData.xml",DAY,rows)
    assert idle_progress(tmp_path, DAY+3600) is None
    snapshot=idle_progress(tmp_path,DAY)
    assert snapshot["state"]=="ready" and snapshot["elapsed_ms"]==16300
    assert [v["ms"] for v in snapshot["leaders"]]==[322,199,131]
    assert "steps" not in json.dumps(snapshot)


def test_silent_view_prefers_live_marker_until_report_is_ready(tmp_path):
    import time
    from backend.managers.startup_impact import idle_progress
    start=int(time.time())-26
    marker=tmp_path/"StartupImpactInProgress.txt"
    marker.write_text(f"version=1\nstartedAtUtcTicks={ZERO + start*10000000}\nmodsLoaded=1149\nstage=ApplyPatches\n")
    snap=idle_progress(tmp_path,start-9)
    assert snap["state"]=="loading" and snap["stage"]=="ApplyPatches"
    assert not idle_progress(tmp_path,start+30)


def test_row_marks_only_use_real_samples_for_the_matching_installation(tmp_path):
    from backend.managers.startup_profile import startup_marks
    assert startup_marks(tmp_path, lambda: pytest.fail("must not load trials"))["rows"] == []
    rows = [("a.first", 130), ("a.second", 198), ("a.third", 321), ("a.last", 12)]
    report(tmp_path, "StartupImpactSessions/old.xml", DAY-500, rows)
    report(tmp_path, "StartupImpactData.xml", DAY, [("a.first",203), ("a.second",0), ("a.third",197)])
    now, old = [run(when, "a.first a.second a.third a.last") for when in [DAY, DAY-500]]
    old["files"]["a.second"][0] = "different_installation"
    now["files"]["a.third"] = None
    snap = startup_marks(tmp_path, lambda: [now, old])
    assert snap["session"].startswith("lp-") and snap["started"] == DAY*1000
    assert [r["owner"] for r in snap["rows"]] == ["a.first", "a.second"]
    assert snap["rows"][0]["delta_ms"] == 73
    assert snap["rows"][0]["step"] == ["ApplyPatches", 203]
    assert snap["rows"][1]["delta_ms"] is None
    assert not startup_marks(tmp_path, lambda: [])["rows"]
    assert startup_marks(tmp_path, lambda: pytest.fail("unchanged"), snap["stamp"]) == {"unchanged":True}
    assert not any("path" in r or "worker_steps" in r for r in snap["rows"])


def test_label_reads_only_recent_reports_and_distinguishes_earlier_samples(tmp_path, monkeypatch):
    from backend.managers import startup_impact as impact
    from backend.managers.startup_profile import startup_marks
    import os
    actual = impact.read_report
    calls = []
    def count(path):
        calls.append(path.name)
        return actual(path)
    monkeypatch.setattr(impact, "read_report", count)
    launches = []
    for i in range(8):
        name = "StartupImpactSessions/" + str(i) + ".xml"
        start = DAY + 600*i
        path = report(tmp_path,name,start,[("a.one",i*13)])
        os.utime(path,(start+17,start+17))
        launches.append(run(start,"a.one"))
    snapshot = startup_marks(tmp_path, lambda: launches)
    assert len(calls) == 2
    assert snapshot["rows"][0]["ms"] == 92
    assert snapshot["rows"][0]["delta_ms"] == 13
    assert len(read_startup(tmp_path,launches)["history"]) == 8
