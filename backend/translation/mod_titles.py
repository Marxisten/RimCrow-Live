"""Display-only simplified Chinese Mod titles, independent of the brief audit and aliases."""
import re
import sqlite3
from contextlib import closing
from pathlib import Path


_HAN = re.compile(r"[\u3400-\u9fff]")


def _key(item):
    return (str(item.get("canonical_package_id") or item.get("package_id") or "").strip().lower(),
            str(item.get("name") or "").strip())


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

    def attach(self, mods):
        names = {}
        if self.path.is_file():
            with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)) as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='titles'").fetchone():
                    names = {(pid, source): title for pid, source, title in db.execute("SELECT package_id,source,zh FROM titles")}
        for mod in mods:
            for item in (mod, mod.get("coexist_workshop_variant")):
                if item:
                    # Always set the value so the Steam copy cannot inherit the local copy's title.
                    item["title_zh"] = names.get(_key(item), "")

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
        self.attach(mods)
