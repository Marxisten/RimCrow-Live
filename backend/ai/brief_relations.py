"""Index source rows for the model. Only its verdict determines a Mod's relationship."""
import re
from html import unescape


# Both positive and negative headings merely select rows to be checked. Do not infer a verdict here.
_CONTEXT = re.compile(
    r"compatib|conflict|incompatib|works? with|doesn['’]t work|known issues|supported mods|"
    r"兼容|相容|冲突|衝突|互斥|适配|適配|共存|競合|互換|호환|충돌|совместим|конфликт|kompatib", re.I)
_BOUNDARY = re.compile(r"\n|(?=\[(?:\*|/?o?list|h[1-6])\])", re.I)
_BULLET = re.compile(r"^(?:\[\*\]|[-*•‣]\s+|\d+[.)、]\s*)")
_FORMAT = re.compile(r"\[/?(?:h[1-6]|b|i|u|color)(?:=[^]]*)?\]", re.I)


def review_rows(text):
    """Keep Steam BBCode (including inline lists), Markdown and ordinary bullets in source order."""
    if not _CONTEXT.search(text):
        return []
    rows = []
    heading = ""
    for raw in _BOUNDARY.split(text):
        line = raw.strip()
        if not line or line.lower() in ("[list]", "[olist]"):
            continue
        bullet = _BULLET.match(line)
        if bullet and not heading:
            continue
        if heading and bullet:
            body = line[bullet.end():].strip()
            if body:
                rows.append({"id": len(rows) + 1, "heading": heading, "item": body})
            continue
        title = _FORMAT.sub("", line).strip(" #*")
        is_heading = (len(title) <= 96 and not re.search(r"[。！？!?;；]|[.]$|更新|版本|updates?|changelog", title, re.I)
                      and (len(title) <= 42 or title.endswith((":", "：")) or _FORMAT.match(line)))
        heading = title if is_heading and _CONTEXT.search(title) else ""
    return rows


def mention_pattern(mention):
    return re.compile(r"(?<![a-z0-9_])" + re.escape(mention) + r"(?![a-z0-9_])", re.I)


def bind_checks(answer, rows):
    """A missing or ungrounded row leaves the relationship pass unfinished, even on HTTP 200."""
    checks = answer.pop("checks", None)
    if not isinstance(checks, list) or len(checks) != len(rows):
        return False
    if not all(isinstance(answer.get(key), list) for key in ("conflicts", "related")):
        return False
    pending = {str(row["id"]): row for row in rows}
    by_kind = {"conflicts": [], "related": []}
    seen = set()
    for check in checks:
        if not isinstance(check, dict):
            return False
        row = pending.pop(str(check.get("id")), None)
        if not row:
            return False
        kind = check.get("kind")
        if kind == "none":
            continue
        if kind not in ("conflict", "conditional", "compatible", "related", "uncertain"):
            return False
        name = str(check.get("name") or "").strip()
        if not name or not mention_pattern(name).search(unescape(row["item"])):
            return False
        condition = str(check.get("condition") or "").strip()
        if kind == "conditional" and not condition:
            return False
        entry = {"name": name, "quote": row["item"], "relation": kind, "condition": condition}
        by_kind["conflicts" if kind in ("conflict", "conditional") else "related"].append(entry)
        seen.add(name.casefold())
    # An explicit row verdict takes precedence over duplicate free-form mentions.
    for key, verified in by_kind.items():
        for other in answer[key]:
            name = other.get("name") if isinstance(other, dict) else other
            if str(name).casefold() not in seen:
                verified.append(other)
        answer[key] = verified
    return True
