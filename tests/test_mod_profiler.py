import gzip
import json
import struct
import pytest
from backend.managers.mod_profiler import read_profile
from backend.managers.performance_sampler import configure_profiler, configure_sampling

SESSION = "20261224235201001-912"
START = 1798128000000


def block(at, name="mod.alpha", area="draw", page="Dynamic"):
    data = dict(area=area, page=page, entries=[[name, "Drawing", "Alpha.Draw", "Steel", "ludeon.rimworld", "", "other.type", "mod.fix"]],
                frames=[[at, 76000, 2, "thing:Steel", [0, 32000, 7, 13000]]], native=[[0,32000,32000,7,1,1,42,13000]], omitted=1, lost=0)
    raw = gzip.compress(json.dumps(data).encode())
    title = (area + "\t" + page).encode()
    return struct.pack("<4sIqiiH", b"RCD1", len(raw), at, 76000, 1, len(title)) + title + raw


def segment(root, n=1, session=SESSION):
    folder = root / "RimCrowProfiler"
    folder.mkdir(exist_ok=True)
    return folder / f"{session}-{n:06d}.rcp"


def test_no_log_needed_replay_follows_only_complete_blocks(tmp_path):
    assert read_profile(tmp_path)["sessions"] == []
    segment(tmp_path).write_bytes(block(START) + block(START+1000))
    file = segment(tmp_path, 2)
    file.write_bytes(block(START+2000) + block(START+3000)[:32])
    data = read_profile(tmp_path, seconds=2)
    assert data["session"] == SESSION
    assert [b["frames"][0][0] for b in data["blocks"]] == [START+1000,START+2000]
    assert [p[0] for p in data["timeline"]] == [START, START+1000, START+2000]
    assert data["blocks"][0]["entries"][0][0] == "mod.alpha"
    assert data["blocks"][0]["omitted"] == 1
    file.write_bytes(block(START+2000) + block(START+3000))
    assert read_profile(tmp_path)["timeline"][-1][0] == START+3000
    assert read_profile(tmp_path, SESSION, START, 1)["blocks"][0]["frames"][0][0] == START


def test_no_path_or_invalid_data_injection(tmp_path):
    segment(tmp_path).write_bytes(block(START) + b"RCD1" + b"\xff"*48)
    (tmp_path / "RimCrowProfiler" / "Player.log").write_bytes(block(START))
    for arg in ("..", "Player.log", str(tmp_path), [], "20261224235201001-914"):
        with pytest.raises(ValueError):
            read_profile(tmp_path, arg)
    with pytest.raises(ValueError):
        read_profile(tmp_path, seconds=1000000)
    assert len(read_profile(tmp_path)["timeline"]) == 1
    bad = gzip.compress(b" " * 9000000)
    segment(tmp_path, 2).write_bytes(struct.pack("<4sIqiiH", b"RCD1", len(bad), START+1000, 76000, 1, 12) + b"draw\tDynamic" + bad)
    view = read_profile(tmp_path)
    assert len(view["blocks"]) == 1 and view["skipped"] > 0


def test_profiler_flag_is_independent_and_off_by_default(tmp_path):
    pack = tmp_path / "toolmods/RimCrowCompanion"
    (pack/"About").mkdir(parents=True)
    (pack/"About/About.xml").write_text("<x><packageId>rimcrow.companion</packageId></x>")
    assets = tmp_path / "build/sampling"
    assets.mkdir(parents=True)
    for name in ["RimCrowProfiler", "RimCrowTiming"]:
        (assets / f"{name}.dll").write_bytes(b"MZ"+b"x"*1200)
    args = tmp_path/"toolmods", tmp_path, "1.7.5041", True
    assert not configure_profiler(*args)["enabled"]
    assert not (pack/"1.7").exists()
    configure_sampling(*args, True)
    assert configure_profiler(*args, True)["enabled"]
    assert (pack/"1.7/Assemblies/RimCrowProfiler.dll").is_file()
    assert not configure_profiler(*args,False)["enabled"]
    assert configure_sampling(*args)["enabled"]
    with pytest.raises(ValueError):
        configure_profiler(*args[:2],"1.6", True, True)
    with pytest.raises(ValueError):
        configure_profiler(*args[:3],False, True)


def test_tabs_and_sessions_never_mix(tmp_path):
    other = "20261224235411111-674"
    segment(tmp_path).write_bytes(block(START, page="绘制") + block(START+1000, area="tick", page="刻"))
    segment(tmp_path, session=other).write_bytes(block(START+2000, "other"))
    assert read_profile(tmp_path)["session"] == other
    previous = read_profile(tmp_path, SESSION)
    assert len(previous["pages"]) == 2 and len(previous["blocks"]) == 1
    assert previous["page"] == "tick\t刻"
    drawing = read_profile(tmp_path, SESSION, page="draw\t绘制")
    assert len(drawing["timeline"]) == 1 and drawing["blocks"][0]["page"] == "绘制"
    assert drawing["blocks"][0]["native"][0][5] == 1
    with pytest.raises(ValueError):
        read_profile(tmp_path, SESSION, page="wrong")


def test_bridge_status_is_independent_of_samples(tmp_path):
    path = segment(tmp_path).parent / "bridge.rcstate"
    state = dict(session=SESSION, at=START, state="closed", area="", page="")
    path.write_text("RCD1\n" + json.dumps(state))
    assert read_profile(tmp_path)["live"] == state
    path.write_text("not RimCrow")
    assert read_profile(tmp_path)["live"] == {}


def test_api_profile_guard_and_manual_ai(tmp_path):
    from types import SimpleNamespace as NS
    from backend.api import API
    api = object.__new__(API)
    api.active_context = NS(profile_id="default", user_data_path=str(tmp_path))
    api._ai_check_enable_with_config = lambda: {"status":"success"}
    invocations = []
    def fake(**opts):
        invocations.append(opts["messages"])
        return NS(choices=[NS(message=NS(content='{"row":1,"reason":"Draw cost rose","next":"Try By Def"}'))])
    api.ai_mgr = NS(llm=NS(completion=fake), _get_llm_kwargs=lambda override:dict(override),
                    _message_text=str, _split_inline_reasoning_from_content=lambda content:(content,""))
    segment(tmp_path).write_bytes(block(START) + block(START+1000))
    assert api.mod_profiler_read("other")["status"]=="error"
    assert api.mod_profiler_read("default","../../bad")["status"]=="error"
    data=api.mod_profiler_read("default",SESSION,0,5,"draw\tDynamic",START)["data"]
    assert data["window"]==[START,START+1000] and len(data["blocks"])==1
    args = SESSION, "draw\tDynamic", START+1000, 2, START+1000
    assert api.mod_profiler_analyze("other", *args)["status"]=="error"
    assert api.mod_profiler_analyze("default",SESSION,"x",START,2,START)["status"]=="error"
    assert not invocations
    result = api.mod_profiler_analyze("default", *args)
    assert result["status"]=="success"
    assert result["data"]["focus"]["owner"]=="mod.alpha"
    assert len(invocations)==1
    api._ai_check_enable_with_config = lambda: {"status":"error"}
    assert api.mod_profiler_analyze("default", *args)["status"]=="error"
    assert len(invocations)==1



def test_fractional_native_reference_is_skipped_without_breaking_history(tmp_path):
    original = block(START)
    header = struct.Struct("<4sIqiiH")
    magic, _, at, peak, clicks, n = header.unpack_from(original)
    title = original[header.size:header.size+n]
    data = json.loads(gzip.decompress(original[header.size+n:]))
    data['native'][0][0] = 0.5
    bad = gzip.compress(json.dumps(data).encode())
    segment(tmp_path).write_bytes(header.pack(magic,len(bad),at,peak,clicks,n)+title+bad+block(START+1000))
    result = read_profile(tmp_path)
    assert result['window'] == [START+1000] and result['skipped'] == 1
