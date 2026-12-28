"""Display-only simplified Chinese Mod titles, independent of the brief audit and aliases."""
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path


_HAN = re.compile(r"[\u3400-\u9fff]")


def _key(item):
    return (str(item.get("canonical_package_id") or item.get("package_id") or "").strip().lower(),
            str(item.get("name") or "").strip())


def _origin(item):
    # Workshop IDs survive a library move. Independent local forks can share a package ID.
    wid = str(item.get("workshop_id") or "").strip()
    if wid.isdigit() and item.get("store") not in ("local", "self"):
        return "steam:" + wid
    path = item.get("path_hash")
    return "local:" + str(path) if path else ""


def _valid(title):
    return (isinstance(title, str) and 0 < len(title.strip()) <= 160 and _HAN.search(title)
            and not re.search(r"[\x00-\x1f<>]", title))


class ModTitleCache:
    def __init__(self, path):
        self.path = Path(path).resolve()

    def display(self, profile_id, chinese=None):
        if chinese is None and not self.path.exists():
            return False
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS display (profile TEXT PRIMARY KEY, chinese INTEGER NOT NULL)")
            if chinese is not None:
                db.execute("INSERT OR REPLACE INTO display VALUES (?, ?)", (profile_id, int(chinese)))
            row = db.execute("SELECT chinese FROM display WHERE profile=?", (profile_id,)).fetchone()
            return bool(row and row[0])

    def save(self, rows):
        valid = [(str(pid).strip().lower(), source.strip(), title.strip()) for pid, source, title in rows
                 if pid and source and not _HAN.search(source) and _valid(title)]
        if not valid:
            return 0
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS titles (
                package_id TEXT NOT NULL, source TEXT NOT NULL, zh TEXT NOT NULL,
                PRIMARY KEY (package_id, source))""")
            db.executemany("INSERT OR IGNORE INTO titles VALUES (?, ?, ?)", valid)
            return db.total_changes

    def attach(self, mods, *, remember=False):
        items = [item for mod in mods for item in (mod, mod.get("coexist_workshop_variant")) if item]
        names, origins = defaultdict(dict), defaultdict(dict)
        installed = defaultdict(set)
        for item in items:
            installed[_key(item)[0]].add(_origin(item))

        if self.path.is_file():
            with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)) as db:
                tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if "titles" in tables:
                    for pid, source, zh in db.execute("SELECT package_id,source,zh FROM titles"):
                        names[pid][source] = zh
                if "title_origins" in tables:
                    for pid, origin, source in db.execute("SELECT package_id,origin,source FROM title_origins"):
                        origins[pid][origin] = source

        bindings = set()
        for item in items:
            pid, source = _key(item)
            origin = _origin(item)
            # Set both fields even when empty so a Workshop variant cannot inherit the local name.
            item["title_zh"] = names[pid].get(source, "")
            item["previous_title_zh"] = ""
            if not pid or not source or not origin or _HAN.search(source):
                continue
            if item["title_zh"]:
                if remember and origins[pid].get(origin) != source:
                    bindings.add((pid, origin, source))
                continue
            previous = origins[pid].get(origin)
            # Live38 only stored (package ID, original name). Never pick between two
            # editions, or use a title already bound to a different physical source.
            if not origins[pid] and len(installed[pid]) == 1 and len(names[pid]) == 1:
                previous = next(iter(names[pid]))
            if previous:
                item["previous_title_zh"] = names[pid].get(previous, "")

        if bindings:
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("""CREATE TABLE IF NOT EXISTS title_origins (
                    package_id TEXT NOT NULL, origin TEXT NOT NULL, source TEXT NOT NULL,
                    PRIMARY KEY (package_id, origin))""")
                db.executemany("INSERT OR REPLACE INTO title_origins VALUES (?, ?, ?)", bindings)

    def translate(self, mods, request):
        self.attach(mods)
        keys = {}
        for mod in mods:
            pid, source = _key(mod)
            if pid and source and not mod["title_zh"] and not _HAN.search(source):
                keys.setdefault((pid, source), f"t{len(keys)}")
        if not keys:
            return
        translated = request({key: source for (_, source), key in keys.items()})
        self.save((pid, source, translated.get(key)) for (pid, source), key in keys.items())
        self.attach(mods, remember=True)
