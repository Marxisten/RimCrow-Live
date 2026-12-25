import json
from types import SimpleNamespace as NS

import pytest

from backend.api import API, ModDAO
from backend.ai.startup_ai import evidence, analyze


def data():
    return dict(current=dict(kind="native", elapsed_ms=9500, count=118, started=10,
                             stages=[dict(name="LoadModXml",ms=2100)],
                             signals=dict(repeat=dict(key="secret",span_ms=100, count=3,files=20))),
                previous=dict(kind="native", elapsed_ms=6000, count=114,signals={}), comparable=True,
                rows=[dict(owner="demo.mod", ms=1000,worker_ms=0, delta_ms=750,
                           name="D:/secret", steps=[["ApplyPatches", 988]],added=False)] +
                     [dict(owner="mod."+str(n), ms=10+n, delta_ms=1, added=True) for n in range(86)])


def test_ai_uses_bounded_local_numeric_data_no_free_text_or_paths():
    view = data()
    payload = evidence(view)
    assert payload["rows"][0]["owner"]=="demo.mod"
    assert len(payload["rows"])<=16 and "secret" not in json.dumps(payload)
    calls = []
    def reply(**kwargs):
        calls.append(kwargs)
        message = NS(content='{"row":1,"reason":"耗时增加","next":"复测","owner":"unknown.mod"}')
        return NS(choices=[NS(message=message,finish_reason="stop")])
    manager=NS(llm=NS(completion=reply),_get_llm_kwargs=lambda o:o,_message_text=str,
               _split_inline_reasoning_from_content=lambda text:(text,""))
    result=analyze(manager,payload)
    assert result["focus"]["owner"]=="demo.mod" and "unknown" not in json.dumps(result)
    assert len(calls)==1 and len(calls[0]["messages"])==2
    assert calls[0]["llm_kwargs"]["enable_reasoning"] is False
    assert "secret" not in str(calls[0])


def test_new_mod_without_evidence_is_not_a_recommendation():
    view=data()
    view["current"]["kind"]="log"
    view["rows"]=[dict(owner="a.b",added=True,ms=None),dict(owner="other.b",removed=True)]
    assert not evidence(view)["rows"]
    view["rows"][0]["issues"]=[dict(key="Private.text",line=28,kind="assembly")]
    sample=evidence(view)
    assert sample["rows"][0]["ms"] is None and "Private" not in json.dumps(sample)


def test_api_wrong_profile_and_game_running_write_is_deferred(tmp_path,monkeypatch):
    api=object.__new__(API)
    api.game_monitor=NS(is_game_running=True)
    api.active_context=NS(profile_id="p",user_data_path=str(tmp_path),game_version="1.7",backup_dir=str(tmp_path/"backup"))
    (tmp_path/"Config").mkdir()
    cfg=tmp_path/"Config/Mod_3535481557_LoadingProgressMod.xml"
    xml='<SettingsBlock><ModSettings Class="ilyvion.LoadingProgress.Settings"/></SettingsBlock>'
    cfg.write_text(xml)
    monkeypatch.setattr(ModDAO,"get_startup_assets",lambda *args,**kw: [])
    assert api.startup_profiler_state("other", True)["status"]=="error"
    assert api.startup_profiler_read("other")["status"]=="error"
    assert api.startup_profiler_analyze("other","a","b")["status"]=="error"
    assert not (tmp_path/"RimCrowStartup").exists()
    assert api.startup_profiler_state("p",True)["data"]["pending"]
    assert cfg.read_text()==xml
    assert api.startup_profiler_read("p")["data"]["current"] is None
    assert api.startup_profiler_read("p","../../secret")["status"]=="error"
    assert api.startup_profiler_state("p","false")["status"]=="error"


def test_idle_page_only_exposes_this_boot(tmp_path):
    import time
    now = int(time.time()) - 90
    api = object.__new__(API)
    api.active_context = NS(profile_id="p", user_data_path=str(tmp_path))
    session = dict(state="running", profile_id="p", requested_at=now * 1000)
    api.game_monitor = NS(is_game_running=True, get_runtime_session_data=lambda: session)
    file = tmp_path / "StartupImpactInProgress.txt"
    file.write_text(f"version=1\nstartedAtUtcTicks={621355968000000000+(now+12)*10000000}\nstage=ApplyPatches\n")
    current = api.monitor_startup_progress()
    assert current["state"] == "loading" and "XML" in current["title"]
    assert current["clock"].startswith("01:") and current["leaders"] == []
    session.update(requested_at=(now+70)*1000)
    assert api.monitor_startup_progress() is None
    (tmp_path / "Logs").mkdir()
    (tmp_path / "Logs/Player.log").write_text("Started: 2021-02-12 10:00:00")
    assert api.monitor_startup_progress() is None
    api.game_monitor.is_game_running = False
    assert api.monitor_startup_progress() is None
