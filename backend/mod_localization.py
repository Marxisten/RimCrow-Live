"""Physical Mod evidence and profile-specific Chinese pack reviews.

This index never writes load order, sorting rules, About.xml or AI brief records.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import json
import os
import re
import sqlite3
import threading
from typing import Callable

from backend.localization_files import read_terms
from backend.load_order.language_pack_ownership import (
    _extract_candidate_package_ids_from_mod, _get_user_rule_override,
)

_NOISE = {"unlimitedhugs.hugslib", "brrainz.harmony"}
_TRANSLATION = re.compile(
    r"(?:简繁|繁简|简体|簡體|繁體|简中|簡中|繁中|简|繁|自用|简体中文|中文)?"
    r"(?:汉化|漢化|中文翻译|中文翻譯|中文化|中文)(?:补丁|補丁|版|包|模组)?"
    r"|(?:simplified\s*)?chinese(?:\s*(?:simplified|translation|localization|patch|pack))?"
    r"|(?<![a-z])(?:zh(?:[-_.\s]*(?:cn|hans|pack))?|chs|cn)(?![a-z])", re.I)
_PREFIX = re.compile(r"^\s*[\[【(]\s*(?:v?\d+\.\d+(?:[\s.,~-]*\d+)*|[^\]】)]{1,12})[\]】)]", re.I)


def canonical(token):
    return str(token or "").strip().casefold().removesuffix("_steam")


def _names(name, pack=False):
    if pack:
        name = _TRANSLATION.sub(" ", name)
    return {s for item in [name, _PREFIX.sub("", name)]
            if len(s := re.sub(r"[\W_]+", "", item.casefold())) >= 4}


def _identity(row, terms):
    return [row.get(field) for field in (
        "path_hash", "package_id", "workshop_id", "version", "local_version_id",
        "mod_update_time", "name", "description")] + [terms["stamp"]]


def _revision(row, version, active, conditions):
    relevant = {key for key in conditions if key in active}
    if "ludeon.rimworld.*" in conditions:
        relevant.update(k for k in active if k.startswith("ludeon.rimworld."))
    return json.dumps([2, version, sorted(relevant), row["pid"], row["path"], row.get("version"),
                       row.get("mod_update_time"), row.get("file_modify_time"), row.get("file_size"),
                       row.get("local_version_id")], default=str)


def _assets(rows):
    result = {}
    for parent in rows:
        for row in (parent, parent.get("coexist_workshop_variant")):
            if not row or row.get("disabled") or row.get("isMissing") or not row.get("path_hash"):
                continue
            pid = canonical(row.get("canonical_package_id") or row.get("package_id"))
            if (not pid or pid in ("ludeon.rimworld", "rimcrow.companion") or pid.startswith("ludeon.rimworld.")
                    or row.get("source") in ("core", "dlc") or row.get("state", "present") != "present"
                    or not row.get("path")):
                continue
            result[row["path_hash"]] = dict(row, pid=pid)
    def present(key):
        return os.path.isdir(result[key]["path"])
    if len(result) >= 256:
        with ThreadPoolExecutor(max_workers=4, thread_name_prefix="zh-folders") as pool:
            return {k: result[k] for k, ok in zip(result, pool.map(present, result)) if ok}
    return {k: row for k, row in result.items() if present(k)}


def _is_pack(row, terms):
    if row.get("is_language_pack") or row.get("mod_type") == "LanguagePack":
        return True
    # Some translations ship a small assembly or patches and are typed as Mixed.
    return bool(terms["zh"] and not row.get("user_mod_type") and not terms["keys"]
                and _TRANSLATION.search(row.get("name") or ""))


def _candidates(pack, keys, by_pid, by_name, by_key, base_keys, user_rules):
    """Return evidence per physical instance. A name or a load-after hint alone never proves coverage."""
    owners = (pack.get("language_pack_owner_result") or {}).get("owners") or []
    # Public ownership summaries intentionally contain package IDs only. Read the source
    # of an override and its replace/add mode from the original rule, not the summary.
    overrides, replace = _get_user_rule_override(user_rules, pack["pid"])
    manual = {canonical(pid) for pid in overrides}
    dependencies = {canonical(pid) for pid in _extract_candidate_package_ids_from_mod(pack, "dependencies")}
    dependencies = (dependencies & by_pid.keys()) - _NOISE
    evidence = defaultdict(set)

    def include(pid, reason):
        pid = canonical(pid)
        if pid == pack["pid"] or (reason != "manual" and pid in _NOISE):
            return
        for owner in by_pid.get(pid, ()):
            evidence[owner].add(reason)

    for pid in manual:
        include(pid, "manual")
    if not replace:
        for owner in owners:
            pid = canonical(owner.get("package_id"))
            include(pid, "dependency" if pid in dependencies else "rule")
        if not owners:
            for pid in dependencies:
                include(pid, "dependency")
            for pid in _extract_candidate_package_ids_from_mod(pack, "load_after"):
                include(pid, "rule")
        for name in _names(pack.get("name") or "", True):
            for owner in by_name.get(name, ()):
                evidence[owner].add("name")
        stripped = re.sub(r"[._-](?:zh(?:[._-]?(?:cn|hans|pack))?|chs|cn|chinese)$", "", pack["pid"])
        if stripped != pack["pid"]:
            include(stripped, "id")
        # Count rare matching XML keys, not common UI words such as "OK".
        rare = Counter(owner for key in keys if len(by_key.get(key, ())) <= 4
                       for owner in by_key.get(key, ()))
        for owner, count in rare.items():
            if count >= 2 and count >= min(5, len(base_keys[owner]) * .2):
                evidence[owner].add("terms")

    for owner, reasons in sorted(evidence.items()):
        shared = keys & base_keys[owner]
        if shared:
            reasons.add("keys")
        # Forks can share hundreds of fields. Measure coverage of the target Mod, never
        # of the smaller set: a tiny unrelated pack can match every key it contains.
        # A load-after entry by itself is also common for frameworks and sibling mods.
        target_count = len(base_keys[owner])
        strong_overlap = "terms" in reasons and len(shared) >= target_count * (
            .25 if "rule" in reasons else .70)
        certain = ("id" in reasons or strong_overlap
                   or "dependency" in reasons and len(dependencies) == 1 and "name" in reasons
                   or "keys" in reasons and bool(reasons & {"dependency", "name"}))
        source = "manual" if "manual" in reasons else "script" if certain else "candidate"
        yield owner, source, sorted(reasons), shared


def _assemble(profile, rows, terms, user_rules):
    assets, links, lookup = {}, [], {}
    by_name, by_pid = defaultdict(set), defaultdict(set)
    base_keys, packs, stamps = {}, {}, {}
    conditions = set()
    for key, row in rows.items():
        data = terms[key]
        conditions.update(data["conditions"])
        is_pack = _is_pack(row, data)
        if not is_pack and not data["keys"] and not data["zh"] and row.get("mod_type") in ("Audio", "Texture"):
            continue
        stamps[key] = hashlib.sha256(json.dumps(_identity(row, data), default=str).encode()).hexdigest()
        assets[key] = {"pack": is_pack, "total": len(data["keys"]), "native": len(data["native"]),
                       "has_zh": bool(data["zh"]), "incomplete": data["incomplete"]}
        if is_pack:
            if data["zh"] or "zh-CN" in (row.get("supported_languages") or []):
                packs[key] = set(data["zh"])
            continue
        base_keys[key] = set(data["keys"])
        by_pid[row["pid"]].add(key)
        for name in _names(row.get("name") or ""):
            by_name[name].add(key)

    # Only terms used by a pack can be candidates. More than four owners
    # disqualifies a term, so there is no need to retain every owner of it.
    by_key = dict.fromkeys((term for keys in packs.values() for term in keys), ())
    for owner, keys in base_keys.items():
        for term in keys:
            owners = by_key.get(term)
            if owners is not None and len(owners) <= 4:
                by_key[term] = owners + (owner,)

    covered = defaultdict(dict)
    for pack, keys in packs.items():
        row = rows[pack]
        for base, source, reasons, shared in _candidates(row, keys, by_pid, by_name, by_key, base_keys, user_rules):
            signature = [profile, stamps[base], stamps[pack], source, reasons]
            pair = hashlib.sha256(json.dumps(signature).encode()).hexdigest()
            link = {"id": pair, "owner": base, "pack": pack, "source": source,
                    "reasons": reasons, "hits": len(shared), "decision": None}
            links.append(link)
            if source != "manual":
                lookup[pair] = (link, rows[base], row, sorted(shared)[:4])
            matches = covered[base]
            for term in shared:
                matches[term] = matches.get(term, ()) + (pack,)
    # Group by covering packs to keep bridge traffic independent of the number of XML strings.
    for base, keys in base_keys.items():
        groups = defaultdict(list)
        matches = covered.get(base, {})
        for key in keys.difference(terms[base]["native"]):
            groups[matches.get(key, ())].append(key)
        # Sort pack IDs once per group, rather than once for every XML string.
        assets[base]["groups"] = [
            {"packs": sorted(ids), "count": len(values), "examples": sorted(values)[:4]}
            for ids, values in sorted(groups.items(), key=lambda pair: sorted(pair[0]))]
    return {"assets": assets, "links": links, "conditions": sorted(conditions)}, lookup


def _inventory_signature(profile, rows, version, user_rules):
    # Include every input used by the per-asset reader and ownership matcher.
    digest = hashlib.sha256()
    digest.update(json.dumps([profile, version, user_rules], default=str, ensure_ascii=False).encode())
    fields = ("is_language_pack", "mod_type", "user_mod_type", "supported_languages",
              "language_pack_owner_result", "dependencies_mods", "load_after_mods", "rules")
    for key, row in rows.items():
        digest.update(json.dumps([key, _identity(row, {"stamp": ""}), _revision(row, version, (), ()),
                                  *(row.get(field) for field in fields)], default=str, ensure_ascii=False).encode())
    return digest.digest()


def _condition_signature(conditions, active):
    relevant = set(conditions) & active
    if "ludeon.rimworld.*" in conditions:
        relevant.update(k for k in active if k.startswith("ludeon.rimworld."))
    return relevant


class LocalizationIndex:
    """One shared queue for scans. AI requests never hold a database connection or a scan lock."""

    def __init__(self, path):
        self.path = path
        self._scan = threading.Lock()
        self._lock = threading.Lock()
        self._profile = None
        self._assembled = None
        self._lookup = {}
        self._links_by_owner = {}
        self._in_flight = set()
        with closing(self._db()) as db:
            db.executescript("""
              CREATE TABLE IF NOT EXISTS terms (asset TEXT PRIMARY KEY, data TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS decisions (profile TEXT, pair TEXT, answer TEXT NOT NULL,
                PRIMARY KEY (profile, pair));
            """)

    def _db(self):
        return sqlite3.connect(self.path, timeout=10)

    def inventory(self, profile, items, game_version, active_ids, *, deep=True, user_rules=None):
        with self._scan:
            rows = _assets(items)
            active = {canonical(pid) for pid in active_ids}
            match = re.search(r"(\d+)\.(\d+)", str(game_version))
            version = tuple(map(int, match.groups())) if match else None
            signature = _inventory_signature(profile, rows, version, user_rules)
            if not deep and self._assembled:
                previous, relevant, result = self._assembled
                if previous == signature and relevant == _condition_signature(result["conditions"], active):
                    return result
            self._assembled = None
            with closing(self._db()) as db:
                cache = {key: json.loads(raw) for key, raw in db.execute("SELECT asset,data FROM terms") if key in rows}

            def read(key):
                row, prev = rows[key], cache.get(key)
                revision = _revision(row, version, active, prev["conditions"] if prev else [])
                if not deep and prev and prev.get("revision") == revision:
                    return prev
                result = read_terms(row, version, active, prev)
                revision = _revision(row, version, active, result["conditions"])
                return result if result.get("revision") == revision else dict(result, revision=revision)

            with ThreadPoolExecutor(max_workers=4, thread_name_prefix="rimcrow-zh") as pool:
                terms = dict(zip(rows, pool.map(read, rows)))
            updated = [(key, json.dumps(data, ensure_ascii=False)) for key, data in terms.items()
                       if data is not cache.get(key)]
            if updated:
                with closing(self._db()) as db, db:
                    db.executemany("INSERT OR REPLACE INTO terms VALUES (?,?)", updated)
            snapshot, lookup = _assemble(profile, rows, terms, user_rules)
            with self._lock, closing(self._db()) as db:
                for key, answer in db.execute("SELECT pair,answer FROM decisions WHERE profile=?", (profile,)):
                    if key in lookup:
                        lookup[key][0]["decision"] = answer
                self._profile, self._lookup = profile, lookup
                self._links_by_owner = {k: {} for k, row in snapshot["assets"].items() if not row["pack"]}
                for link in snapshot["links"]:
                    self._links_by_owner[link["owner"]][link["pack"]] = link
                self._assembled = signature, _condition_signature(snapshot["conditions"], active), snapshot
            return snapshot

    def missing_keys(self, profile, owner, enabled):
        """Read the full key list only for the open details panel. No source text or filesystem paths."""
        if (not isinstance(owner, str) or not isinstance(enabled, list) or len(enabled) > 1000
                or not all(isinstance(key, str) for key in enabled)):
            raise ValueError("invalid selection")
        with self._lock, closing(self._db()) as db:
            links = self._links_by_owner.get(owner)
            if profile != self._profile or links is None or not links.keys() >= set(enabled):
                raise ValueError("stale selection")

            def get(key):
                row = db.execute("SELECT data FROM terms WHERE asset=?", (key,)).fetchone()
                if not row:
                    raise ValueError("missing index")
                return json.loads(row[0])

            base = get(owner)
            remaining = set(base["keys"]).difference(base["native"])
            for key in set(enabled):
                link = links[key]
                if link["decision"] == "yes" or (not link["decision"] and link["source"] != "candidate"):
                    remaining.difference_update(get(key)["zh"])
            return sorted(remaining)

    def review(self, profile, ids, force, decide: Callable):
        if (not isinstance(ids, list) or not 1 <= len(ids) <= 6 or not all(isinstance(x, str) for x in ids)
                or len(set(ids)) != len(ids) or not isinstance(force, bool)):
            raise ValueError("invalid batch")
        with self._lock:
            if profile != self._profile or any(key not in self._lookup or key in self._in_flight for key in ids):
                raise ValueError("stale inventory")
            current = {key: self._lookup[key][0]["decision"] for key in ids}
            todo = {key: self._lookup[key] for key in ids if force or not current[key]}
            if not todo:
                return {"decisions": current, "usage": {}}
            self._in_flight.update(todo)
        try:
            answers, usage = decide(todo)
            with self._lock:
                if profile != self._profile or not self._lookup.keys() >= todo.keys():
                    raise ValueError("stale result")
                with closing(self._db()) as db, db:
                    db.executemany("INSERT OR REPLACE INTO decisions VALUES (?,?,?)",
                                   [(profile, key, answer) for key, answer in answers.items()])
                for key, answer in answers.items():
                    self._lookup[key][0]["decision"] = answer
                return {"decisions": {**current, **answers}, "usage": usage}
        finally:
            with self._lock:
                self._in_flight.difference_update(todo)
