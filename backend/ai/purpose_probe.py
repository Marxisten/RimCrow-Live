"""Local validation and a single, user-initiated sample per AI purpose."""
import re
import secrets
from types import SimpleNamespace

from backend.ai.def_attachments import AttachmentResolver
from backend.ai.log_context import bind_log_attachments
from backend.ai.mod_briefs import failure_reason, model_request


def build_sample(source):
    filename = "sample.log"
    draft = bind_log_attachments("assistant.log_" + source, source, filename, [])[0]
    marker = "RC-" + secrets.token_hex(5).upper()
    facts = {**draft["source"], "errors": [{"target_line": 37, "message": "Synthetic test " + marker}]}
    attachment = SimpleNamespace(type=draft["kind"], title="Test", summary="", facts=facts)
    variables = AttachmentResolver(None, None).extract_prompt_variables([attachment])
    block = variables["diagnosis_context_block"]
    if (variables.get("diagnosis_context.filename") != filename or
            variables.get("diagnosis_context.source_type") != source or marker not in block):
        raise ValueError("sample_context")
    return marker, block


def probe(manager, config, purpose, *, invoke=False):
    if purpose not in {"brief", "game", "app"}:
        raise ValueError("unknown purpose")
    result = {"purpose": purpose, "sent": False, "ok": False, "reason": "config"}
    try:
        # Build the real effective request without changing saved credentials or defaults.
        opts = {**config, "enable_reasoning": False, "temperature": 0.1}
        kwargs = manager._get_llm_kwargs(opts)
        route = kwargs.get("proxy_url")
        result.update(model=kwargs.get("model") or config.get("model"), route=(
            "environment" if route is None else "proxy" if route else "direct"))
        if purpose != "brief":
            marker, block = build_sample(purpose)
            result["context"] = True
        if not invoke:
            return {**result, "ok": True, "reason": ""}
        kwargs.update(timeout=35.0, max_output_tokens=min(384, int(kwargs.get("max_output_tokens") or 384)))
        result["sent"] = True
        if purpose == "brief":
            adapter = SimpleNamespace(llm=manager.llm, _get_llm_kwargs=lambda _: dict(kwargs),
                                      _message_text=manager._message_text,
                                      _split_inline_reasoning_from_content=manager._split_inline_reasoning_from_content)
            reply = model_request(adapter, "rimcrow.sample")("Adds a blue chair. Do not use with ExampleRed.")
            ok = bool(re.search(r"[\u3400-\u9fff]", str(reply.get("translation") or ""))) and all(
                isinstance(reply.get(field), list) for field in ("conflicts", "related"))
            names = [str(x.get("name") if isinstance(x, dict) else x).lower() for x in (reply.get("conflicts") or [])] if ok else []
            result.update(ok=ok and "examplered" in names, reason="classification" if ok else "format")
        else:
            messages = [{"role":"system","content":"仅返回错误信息中的 RC- 开头的完整标识和 target_line 数字。"},
                        {"role":"user","content":block}]
            response = manager.llm.completion(messages=messages, llm_kwargs=kwargs)
            answer = manager._message_text(response.choices[0].message.content)
            answer, _ = manager._split_inline_reasoning_from_content(answer)
            result["received"] = marker in answer.upper() and bool(re.search(r"\b37\b", answer))
            result.update(ok=result["received"], reason="context")
        if result["ok"]:
            result["reason"] = ""
    except Exception as exc:
        result["reason"] = failure_reason(exc) if result["sent"] else "config"
    return result
