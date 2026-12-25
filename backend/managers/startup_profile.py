"""Join measured launches to their own list snapshots, not today's enabled list."""
from __future__ import annotations

from bisect import bisect_left
from pathlib import Path
from itertools import islice

from .startup_tracking import safe, limited, parse_xml

from .startup_impact import MAX_REPORTS, package, reports
from .startup_signals import headers, signals, ready_time


def _positions(run):
    if not run:
        return {}
    result = {}
    for number, raw in enumerate(run.get("ids", []), 1):
        if not isinstance(raw, str):
            continue
        owner = package(raw)
        if owner and owner not in result:
            result[owner] = (number, raw, (run.get("files") or {}).get(raw))
    return result


def _moved(current, previous):
    # Keep a longest common subsequence of unique package IDs (O(n log n)).
    # Inserting 38 items before a Mod does not make it a reordered Mod.
    tails, owners, parent = [], [], {}
    for owner in current:
        if owner not in previous:
            continue
        position = previous[owner][0]
        n = bisect_left(tails, position)
        parent[owner] = owners[n-1] if n else None
        tails[n:n+1] = [position]
        owners[n:n+1] = [owner]
    moved = set(parent)
    cursor = owners[-1] if owners else None
    while cursor is not None:
        moved.discard(cursor)
        cursor = parent[cursor]
    return moved


def compare_runs(current, previous):
    now, old = _positions(current), _positions(previous)
    moved = _moved(now, old)
    result = []
    for owner in dict.fromkeys([*now, *old]):
        index, label, files = now.get(owner, (None, "", None))
        before, old_label, last = old.get(owner, (None, "", None))
        known = isinstance(files, list) and isinstance(last, list) and len(files) >= 5 and len(last) >= 5
        source = bool(index and before and (label.lower().endswith("_steam") != old_label.lower().endswith("_steam")
                                           or known and (files[0] != last[0] or files[4] != last[4])))
        result.append(dict(owner=owner, index=index, before=before, moved=owner in moved,
                           added=bool(old and index and not before), removed=bool(now and before and not index),
                           source=source, changed=known and not source and files[1:4] != last[1:4]))
    return result


def _index(root, archives):
    items, skipped = reports(root)
    for started, path in headers(root, archives).items():
        # Reference time is the process start, never file modification or launch order.
        matches = [r for r in items if r["kind"] == "native" and "log" not in r
                   and abs(started - r["started"]) <= (10000 if r["early_ms"] else 90000)]
        if len(matches) == 1:
            matches[0].update(log=path, started=started)
        else:
            items.append(dict(id=f"log-{started}", started=started, kind="log", signals={},
                              log=path, elapsed_ms=None, count=None, mods=[], stages=[]))
    items.sort(key=lambda v: v["started"], reverse=True)
    return items[:MAX_REPORTS], skipped


def _fill(item, runs):
    if "log" in item:
        item["signals"] = signals(item.pop("log"), item["started"])
        if item["kind"] == "log":
            item["elapsed_ms"] = item["signals"].get("ready_ms")
    # RimCrow takes the snapshot just before starting the process. Do not borrow
    # an older successful trial when this launch was manual or had other Mods.
    matches = [r for r in runs if 0 <= item["started"] / 1000 - r["date"] <= 300]
    run = max(matches, key=lambda v: v["date"], default=None)
    recorded = [row["owner"] for row in item["mods"] if row["owner"]]
    if run and recorded and not set(recorded).issubset(_positions(run)):
        run = None
    item["manifest"] = bool(run)
    item["trial"] = bool(run and run.get("trial"))
    if not item["count"] and run:
        item["count"] = len(run["ids"])
    return run or (dict(ids=recorded) if recorded else None)


def _summary(item):
    return {key: item.get(key) for key in ("id","kind","started","elapsed_ms","count","trial","menu_ms","hooks")}


def _detail(item):
    return {key: value for key, value in item.items() if key != "mods"}


def _rows(now, old, current, previous, comparable):
    measured = {r["owner"]: r for r in current["mods"] if r["owner"]}
    baseline = {r["owner"]: r for r in (previous or {}).get("mods", []) if r["owner"]}
    # LP's row order is not authoritative for the enabled list.
    order = current["manifest"] and previous and previous["manifest"]
    for row in compare_runs(now, old if now else None):
        mod, prior = measured.get(row["owner"]), baseline.get(row["owner"])
        row.update(ms=None, worker_ms=None, steps=[], worker_steps=[], name="")
        if mod:
            row.update(mod)
        elif prior:
            row["name"] = prior["name"]
        row["previous_ms"] = prior["ms"] if prior else None
        row["delta_ms"] = round(mod["ms"]-prior["ms"], 3) if comparable and mod and prior else None
        if not order:
            row["moved"] = False
        if not current["manifest"]:
            row["index"] = None
        if not previous or not previous["manifest"]:
            row["before"] = None
        yield row


def read_startup(root, runs=(), archives=(), session="", baseline=""):
    """IDs are selected from local metadata. They are never used to build a path."""
    items, skipped = _index(Path(root), archives)
    if not items and not session and not baseline:
        return dict(history=[], current=None, previous=None, rows=[], skipped=skipped, comparable=False)
    by_id = {entry["id"]: index for index, entry in enumerate(items)}
    index = by_id.get(session, -1) if session else 0
    other = by_id.get(baseline, -1) if baseline else index+1
    if index < 0 or other <= index:
        raise ValueError("stale startup")
    current = items[index]
    previous = items[other] if other < len(items) else None
    # Only extract evidence for the selected pair.
    now = _fill(current, runs)
    old = _fill(previous, runs) if previous else None
    comparable = bool(previous and current["kind"] == previous["kind"]
                      and current.get("hooks") == previous.get("hooks")
                      and bool(current.get("menu_ms")) == bool(previous.get("menu_ms"))
                      and current["elapsed_ms"] and previous["elapsed_ms"])
    rows = list(_rows(now, old, current, previous, comparable))
    curves = []
    for item in items:
        if item["kind"] == "log" and "log" in item:
            item["elapsed_ms"] = ready_time(item["log"], item["started"])
        curves.append({r["owner"]:r["ms"] for r in item["mods"] if r["owner"]})
    if current["kind"] == "native":
        for row in rows:
            row["history_ms"] = [curve.get(row["owner"]) for curve in curves]
    return dict(history=[_summary(item) for item in items], current=_detail(current),
                previous=_detail(previous) if previous else None, rows=rows,
                skipped=skipped, comparable=comparable)


def startup_marks(root, load_runs, known_stamp=""):
    """List badges use one completed native launch, never per-row guesses from log gaps."""
    items = sorted(reports(Path(root), history_limit=2)[0], key=lambda v: v["started"], reverse=True)[:2]
    stamp = "|".join(f'{s["id"]}/{s["menu_ms"]}/{len(s["mods"])}' for s in items) or "empty"
    if stamp == known_stamp:
        return {"unchanged": True}
    snapshot = dict(stamp=stamp, started=None, session="", rows=[])
    if not items:
        return snapshot
    runs = load_runs()
    current = items[0]
    now = _positions(_fill(current, runs))
    if not current["manifest"]:
        return snapshot
    baseline = {}
    if len(items) > 1 and items[1]["hooks"] == current["hooks"]:
        previous = items[1]
        prior = _positions(_fill(previous, runs))
        if previous["manifest"]:
            for row in previous["mods"]:
                owner = row["owner"]
                if owner in prior:
                    baseline[owner] = prior[owner][2], row["ms"]
    snapshot.update(started=current["started"], session=current["id"])
    for row in current["mods"]:
        owner = row["owner"]
        if not owner or owner not in now:
            continue
        asset = now[owner][2]
        if (not isinstance(asset, list) or len(asset) != 5 or not asset[0]
                or any(not isinstance(v, str) or len(v) > 180 or "/" in v or "\\" in v for v in asset)):
            continue
        old, ms = baseline.get(owner, (None, None))
        same = old and old[0] == asset[0] and old[-1] == asset[-1]
        snapshot["rows"].append(dict(owner=owner, asset=asset, ms=row["ms"], worker_ms=row["worker_ms"],
                                     step=row["steps"][0] if row["steps"] else None,
                                     delta_ms=round(row["ms"] - ms, 3) if same else None))
    return snapshot


def _assemblies(root):
    """Bounded directory listings only. A namespace match is a lead, not ownership proof."""
    if not root.is_absolute() or not root.is_dir():
        return
    folders = {".", "Common"}
    try:
        index = safe(root, root/"LoadFolders.xml")
        if index.is_file():
            doc = parse_xml(limited(index, 131072))
            for child in islice(doc.iter("li"), 80):
                folder = (child.text or "").replace("\\", "/").strip("/")
                if folder and ".." not in folder and ":" not in folder:
                    folders.add(folder)
        else:
            folders.update(p.name for p in islice(root.iterdir(), 100) if p.name.startswith("1."))
    except (OSError, RuntimeError, ValueError):
        return
    for folder in folders:
        try:
            directory = safe(root, root / folder / "Assemblies")
            if directory.is_dir():
                for dll in islice(directory.glob("*.dll"), 200):
                    yield dll.stem.lower()
        except (OSError, RuntimeError, ValueError):
            continue


def add_evidence(view, assets):
    """Enrich the selected launch locally. Avoid exposing the current library's paths."""
    rows = {row["owner"]: row for row in view["rows"] if not row["removed"]}
    if not rows:
        return
    current = view["current"]["signals"]
    previous = (view["previous"] or {}).get("signals", {})
    previous_errors = {(v["kind"],v["key"]) for v in previous.get("errors", [])}
    newer = [e for e in current.get("errors", []) if (e["kind"],e["key"]) not in previous_errors]
    by_id, workshop = {}, {}
    for item in assets:
        pid = package(item.get("package_id"))
        if pid not in rows:
            continue
        by_id.setdefault(pid, []).append(item)
        if item.get("workshop_id"):
            workshop.setdefault(str(item["workshop_id"]),set()).add(pid)
    def link(pid, kind, key, line):
        issues = rows[pid].setdefault("issues", [])
        if not any(issue["key"] == key for issue in issues):
            issues.append(dict(kind=kind, key=key, line=line))

    ids = workshop.get(current.get("xml_workshop"), set())
    if len(ids) == 1:
        ref = current["repeat"]
        link(next(iter(ids)), "xml", ref["xml"], ref["line"])
    for error in newer:
        ids = workshop.get(error["key"], set())
        if error["kind"] == "patch" and len(ids) == 1:
            link(next(iter(ids)), "patch", error["key"], error["line"])
    classes = {e["key"].lower():e for e in newer if e["kind"] == "ctor"}
    if classes:
        candidates = [r for r in rows.values() if r["added"] or r["source"] or r["changed"]]
        for row in candidates[:120]:
            items = by_id.get(row["owner"], [])
            if len(items) != 1:
                continue
            for dll in _assemblies(Path(items[0].get("path") or "")):
                if dll in classes:
                    info = classes[dll]
                    link(row["owner"], "assembly", info["key"], info["line"])
