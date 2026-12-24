import json
import re
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from backend.ai.purpose_probe import probe
from backend.settings import settings


@pytest.fixture(autouse=True)
def debug_sample(monkeypatch):
    monkeypatch.setattr(settings.config, "debug_mode", True)


def test_system_diagnostic_needs_debug_and_cannot_send_without_it(monkeypatch):
    from backend.api import API
    monkeypatch.setattr(settings.config, "debug_mode", False)
    api = API.__new__(API)
    api.ai_mgr = manager()
    result = api.ai_probe_purpose("app", {}, True)
    assert result["data"] == {"ok":False, "reason":"debug", "sent":False}
    api.ai_mgr.llm.completion.assert_not_called()



def manager():
    return SimpleNamespace(
        _get_llm_kwargs=lambda _: {"model":"example", "api_key":"never-echo", "proxy_url":""},
        llm=Mock(), _message_text=str, _split_inline_reasoning_from_content=lambda value:(value, ""),
    )


@pytest.mark.parametrize("purpose", ["game","app","brief"])
def test_only_user_requested_probe_invokes_sample(purpose):
    mgr = manager()
    local = probe(mgr, {}, purpose)
    assert local["ok"] and not local["sent"] and "never-echo" not in str(local)
    mgr.llm.completion.assert_not_called()

    def complete(*, messages, llm_kwargs):
        assert llm_kwargs["max_output_tokens"] <= 384
        body = messages[-1]["content"]
        if purpose == "brief":
            assert "ExampleRed" in body
            answer = json.dumps({"translation":"增加蓝色椅子。","conflicts":[{"name":"ExampleRed"}],"related":[]})
        else:
            assert "sample.log" in body
            answer = re.search(r"RC-[A-F0-9]{10}", body)[0] + " 37"
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=answer))])
    mgr.llm.completion.side_effect = complete
    result = probe(mgr, {}, purpose, invoke=True)
    mgr.llm.completion.assert_called_once()
    assert result["sent"] and result["ok"] and "never-echo" not in str(result)


@pytest.mark.parametrize("route,system,mode",[
    (None, False, "environment"), ("", True, "direct"),
    ("http://user:password@example.invalid", False, "manual"), ("http://local", True, "system")])
def test_saved_route_uses_ai_policy_without_exposing_credentials(monkeypatch,route,system,mode):
    from backend.api import API, network_mgr
    monkeypatch.setattr(network_mgr,"uses_system_proxy",lambda:system)
    api = API.__new__(API)
    api.ai_mgr = manager()
    api.ai_mgr._get_llm_kwargs = lambda: {"proxy_url":route, "api_key":"never-echo"}
    assert api.ai_saved_route()["data"] == {"mode":mode, "enabled":bool(settings.config.network.use_proxy_on_ai)}
    api.ai_mgr.llm.completion.assert_not_called()


def test_generic_reply_is_not_success():
    mgr = manager()
    mgr.llm.completion.return_value = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='{}'))])
    for purpose in ("brief","game","app"):
        result = probe(mgr, {}, purpose, invoke=True)
        assert not result["ok"] and result["sent"]
