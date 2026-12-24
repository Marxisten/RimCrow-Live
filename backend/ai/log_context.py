"""日志预检、估算和会话执行共用的来源校验。"""
from backend.i18n.messages import tr
from backend.settings import settings


class LogContextError(ValueError):
    """在调用模型前可直接向用户解释的问题。"""


def check_log_source(source: str, filename: str) -> None:
    if source == "app" and not settings.config.debug_mode:
        raise LogContextError(tr("api.ai.app_log_requires_debug", "软件日志分析仅在 Debug 模式下可用。"))
    if source not in {"app", "game"} or not filename or filename in {".", ".."} or any(c in filename for c in ("/", "\\", ":")):
        raise LogContextError(tr("api.ai.log_file_invalid", "请先选择当前日志文件，再发送分析。"))


def bind_log_attachments(assistant_id, source, filename, attachments):
    """文件和标签必须一致。未框选时仅为日志助手补充当前文件的摘要请求。"""
    expected = {"assistant.log_game": "game", "assistant.log_app": "app"}.get(assistant_id)
    drafts = [d for d in attachments if isinstance(d, dict) and d.get("kind") == "diagnosis_context"]
    if not expected and not drafts:
        return attachments
    check_log_source(source, filename)
    if (expected and source != expected) or any(
        (d.get("source") or {}).get("source_type") != source or (d.get("source") or {}).get("filename") != filename
        for d in drafts
    ):
        raise LogContextError(tr("api.ai.log_change", "日志来源或文件已切换，请重新选择要分析的日志。"))
    if drafts:
        return attachments
    return [*attachments, {
        "kind": "diagnosis_context",
        "source": {"owner_type": "log_viewer", "source_type": source, "filename": filename},
        "selector": {"mode": "all", "values": []},
        "snapshot": {},
    }]
