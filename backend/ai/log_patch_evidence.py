"""Optional, read-only evidence for explicit, mod-conditional XML category patches."""
import os
import re
from itertools import islice
from pathlib import Path, PureWindowsPath

from lxml import etree


def _read_xml(path, base, budget):
    try:
        if not path.is_file() or not path.resolve().is_relative_to(base):
            return None
        size = path.stat().st_size
        if size > min(512 * 1024, budget[0]):
            return None
        budget[0] -= size
        with path.open("rb") as stream:
            data = stream.read(size)
        return etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True))
    except (OSError, ValueError, RuntimeError, etree.XMLSyntaxError):
        return None


def _version(tag):
    match = re.fullmatch(r"v?(\d{1,3})\.(\d{1,3})(?:\..*)?", str(tag))
    return tuple(map(int, match.groups())) if match else ()


def _patches(root, version, owner, budget):
    try:
        if not (root / "LoadFolders.xml").is_file():
            return
        base = root.resolve()
        manifest = _read_xml(root / "LoadFolders.xml", base, budget)
        if manifest is None:
            return
        versions = {_version(v.tag): v for v in manifest if () < _version(v.tag) <= version}
        if not versions:
            return
        for item in versions[max(versions)].findall("li"):
            if item.get("IfModActive", "").strip().lower() != owner or len(item.attrib) != 1:
                continue
            sub = PureWindowsPath((item.text or "").strip())
            if sub.anchor or ".." in sub.parts or ":" in str(sub) or not sub.parts:
                continue
            folder = root.joinpath(*sub.parts, "Patches")
            if not folder.resolve().is_relative_to(base) or not folder.is_dir():
                continue
            with os.scandir(folder) as entries:
                for entry in islice(entries, 96):
                    if entry.name.lower().endswith(".xml"):
                        path = Path(entry.path)
                        xml = _read_xml(path, base, budget)
                        if xml is not None and xml.tag == "Patch":
                            yield path.name, xml
    except (OSError, ValueError, RuntimeError):
        return


def find_category_patch(snapshot, candidate, owner):
    """Only report a literal XPath and value. An observed operation is not proof of causation."""
    info, assets = snapshot
    version = _version(info.get("version"))
    pid = (owner.get("package_id") or "").strip().lower()
    name, category = candidate.get("def_name"), candidate.get("category")
    if not version or not pid or not name or not category:
        return {}
    target = f'Defs/ThingDef[defName="{name}"]'
    budget = [16 * 1024 * 1024]
    for asset in islice(assets, 2048):
        if not asset.get("path") or not asset.get("package_id"):
            continue
        for filename, patch in _patches(Path(asset["path"]), version, pid, budget):
            for op in patch.findall("Operation"):
                kind = op.get("Class")
                if kind not in ("PatchOperationAdd", "PatchOperationReplace") or len(op.attrib) != 1:
                    continue
                xpath = (op.findtext("xpath") or "").strip().replace("'", '"')
                expected = target + ("/designationCategory" if kind == "PatchOperationReplace" else "")
                value = op.find("value/designationCategory")
                if xpath != expected or value is None or value.attrib or (value.text or "").strip() != category:
                    continue
                return {"package_id": asset["package_id"], "position": asset.get("position"),
                        "name": asset.get("name"), "operation": kind,
                        "evidence": f"{filename[:100]}:{op.sourceline} → designationCategory={category[:100]}"}
    return {}
