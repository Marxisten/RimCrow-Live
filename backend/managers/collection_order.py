"""Resolve a Workshop order against usable files in the current RimCrow profile."""
from pathlib import Path
from xml.etree import ElementTree as ET

from backend.managers.mod_trash import mod_trash, path_key
from backend.utils.tools import normalize_package_id, normalize_workshop_id


def _matches_about(mod, package_id):
    try:
        root = ET.parse(Path(mod["path"]) / "About" / "About.xml").getroot()
    except (OSError, ET.ParseError, ValueError, LookupError):
        return False
    return root.tag.lower() == "modmetadata" and any(
        child.tag.lower() == "packageid" and normalize_package_id(child.text) == package_id
        for child in root
    )


def _index(mods, blocked):
    by_workshop, local_by_package = {}, {}
    for primary in mods:
        for mod in (primary, primary.get("coexist_workshop_variant")):
            if not mod:
                continue
            pid = normalize_package_id(mod.get("package_id"))
            if (not pid or pid == "ludeon.rimworld" or pid.startswith("ludeon.rimworld.")
                    or mod.get("source") in {"dlc", "core", "tool"} or mod.get("disabled")
                    or mod.get("state", "present") != "present" or not mod.get("path")
                    or path_key(mod["path"]) in blocked):
                continue
            wid = normalize_workshop_id(mod.get("workshop_id"), digits_only=True)
            token = pid if mod is primary else pid + "_steam"
            if wid:
                by_workshop.setdefault(wid, (token, mod))
            elif mod.get("store") in {"local", "self"}:
                local_by_package[pid] = (token, mod)
    return by_workshop, local_by_package


def collection_order_report(children, visible_mods, expanded_mods=(), disabled=()):
    """Keep Workshop identity when an installed manager copy shadows a Steam copy."""
    trash = mod_trash.entries()
    blocked = {path_key(item["path"]) for item in trash}
    sources = [_index(mods, blocked) for mods in (visible_mods, expanded_mods)]
    trashed = {str(item.get("workshop_id")) for item in trash}
    disabled_ids = {str(item.get("workshop_id")) for item in disabled}
    ordered, skipped = {}, []
    for child in children:
        child = child if isinstance(child, dict) else {}
        wid = normalize_workshop_id(child.get("workshop_id"), digits_only=True)
        pid = normalize_package_id(child.get("package_id"))
        reason = "missing"
        if (not wid or (child.get("item_type") or "mod") != "mod"
                or str(child.get("consumer_app_id") or 294100) != "294100"):
            reason = "invalid"
        else:
            for index, (by_workshop, by_package) in enumerate(sources):
                match = by_workshop.get(wid) or (None if wid in trashed | disabled_ids else by_package.get(pid))
                if not match:
                    continue
                token, mod = match
                canonical = normalize_package_id(token)
                if canonical in ordered:
                    reason = "duplicate"
                elif not _matches_about(mod, canonical):
                    reason = "invalid"
                elif index == 1:
                    reason = "self" if mod.get("store") == "self" else "workshop"
                else:
                    ordered[canonical] = token
                    reason = ""
                break
            else:
                if wid in trashed:
                    reason = "trash"
                elif wid in disabled_ids:
                    reason = "disabled"
        if reason:
            skipped.append({"workshop_id": wid, "reason": reason})
    return {"package_ids": list(ordered.values()), "skipped": skipped}


def resolve_collection_order(children, visible_mods):
    return collection_order_report(children, visible_mods)["package_ids"]
