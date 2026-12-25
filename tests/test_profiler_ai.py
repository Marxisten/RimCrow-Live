import json
from types import SimpleNamespace as NS
import pytest

from backend.ai.profiler_ai import evidence, analyze


def window(owner="demo.render"):
    return dict(page="draw\tD:/secret should not be sent", blocks=[
        dict(entries=[
            [owner, "player text not to share", "Mod.Work.Draw", "Steel", "steel.owner", "Mod.Work"],
            ["ludeon.rimworld", "Pawn", "Verse.Draw", "", "", "Verse.Pawn", "other.type", "mod.fix"],
            [owner, "other", "Mod.Work.Update", "", "", ""],
        ],lost=0,omitted=0,frames=[
            [1000+i*15,16000,i,"",[0,1200,2,1000,1,6000,1,5000]] for i in range(12)
        ]+[[1300,115000,12,"thing:Steel:steel.owner",[0,99000,4,84000,1,6000,1,5000,2,5000,2,4000]]])
    ])


def manager(raw):
    calls = []
    def completion(**kw):
        calls.append(kw)
        return NS(choices=[NS(message=NS(content=raw),finish_reason="stop")])
    return NS(llm=NS(completion=completion), _get_llm_kwargs=lambda override: dict(override),
              _message_text=str, _split_inline_reasoning_from_content=lambda text:(text,"")), calls


def test_evidence_excludes_private_fields_uses_self_and_compares_other_cycles():
    local = evidence(window(),1300,12)
    assert local["root_ms"] == 115 and local["baseline_ms"] == 16
    assert local["click"] == "thing:Steel"
    first = local["rows"][0]
    assert first["owner"] == "demo.render" and first["method"] == "Mod.Work.Draw"
    assert first["ms"] == 88 and first["baseline_ms"] == 1
    assert first["calls"] == 6 and first["rise_ms"] == 87
    for text in ["steel.owner", "player text", "D:/secret"]:
        assert text not in json.dumps(local)


def test_only_report_the_evidence_row_not_model_generated_names():
    ai,calls = manager('{"row":1,"reason":"绘制明显增加","next":"切换到 By Def 对照","owner":"fake"}')
    result = analyze(ai, evidence(window(),1300,12))
    assert result["focus"]["owner"] == "demo.render"
    assert "fake" not in json.dumps(result)
    assert len(calls)==1 and calls[0]["llm_kwargs"]["enable_reasoning"] is False
    assert calls[0]["llm_kwargs"]["max_output_tokens"]<=600
    assert len(calls[0]["messages"])==2
    assert "player text" not in str(calls[0]["messages"])


def test_do_not_blame_core_or_an_unmeasured_mod():
    for owner in ("ludeon.rimworld",""):
        ai,_=manager('{"row":1,"reason":"已找到","next":"采样"}')
        result=analyze(ai,evidence(window(owner),1300,12))
        assert not result["focus"]
    ai,_=manager('{"row":800,"reason":"任意","next":"复核"}')
    result=analyze(ai,evidence(window(),1300,12))
    assert not result["focus"]
    with pytest.raises(ValueError):
        evidence(window(),1301,12)
    with pytest.raises(ValueError):
        evidence(window(),1300,10000)


def test_no_untrusted_answer_or_hidden_reasoning_returned():
    ai,_=manager("<think>Do not show</think>unfinished response")
    with pytest.raises(ValueError):
        analyze(ai,evidence(window(),1300,12))

def test_long_stall_whose_start_overlaps_a_click_keeps_its_context():
    view = window()
    frames = view["blocks"][0]["frames"]
    frames[-2][3] = "research:StateA:demo.research"
    frames[-1][:4] = [1980, 780000, 12, ""]
    assert evidence(view, 1980, 12)["click"] == "research:StateA"
    frames[-1][1] = 16000
    assert evidence(view, 1980, 12)["click"] == ""
