"""Local SQLite store for Zhiji. No transcripts, embeddings or executable actions."""
from contextlib import contextmanager
from datetime import datetime
import json
from pathlib import Path
import sqlite3

ERRORS = (sqlite3.Error, OSError, ValueError, TypeError, KeyError)
LIMITS = {"配置": 12, "诊断": 60, "操作": 30}


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


class Store:
    def __init__(self, folder):
        self.path = Path(folder) / "zhiji.sqlite3"

    @contextmanager
    def db(self):
        self.path.parent.mkdir(exist_ok=True, parents=True)
        con = sqlite3.connect(self.path, timeout=2)
        con.row_factory = sqlite3.Row
        try:
            with con:
                con.execute("PRAGMA secure_delete=ON")
                con.execute("PRAGMA temp_store=MEMORY")
                con.execute("""CREATE TABLE IF NOT EXISTS prefs (
                    key TEXT PRIMARY KEY, value TEXT NOT NULL)""")
                con.execute("""CREATE TABLE IF NOT EXISTS timeline (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, tag TEXT NOT NULL,
                    observed TEXT NOT NULL, body TEXT NOT NULL, solution TEXT)""")
                con.execute("CREATE INDEX IF NOT EXISTS by_topic ON timeline(kind,tag,id)")
                yield con
        finally:
            con.close()

    def prefs(self):
        if not self.path.exists():
            return {}
        with self.db() as con:
            return dict(con.execute("SELECT key,value FROM prefs"))

    def update(self, **entries):
        with self.db() as con:
            con.executemany("INSERT OR REPLACE INTO prefs(key,value) VALUES (?,?)",
                            [(key,str(val)) for key,val in entries.items()])

    def items(self, kind, tag=None, count=5):
        if not self.path.exists():
            return []
        with self.db() as con:
            return [dict(row) for row in con.execute(
                "SELECT * FROM timeline WHERE kind=? AND (? IS NULL OR tag=?) ORDER BY id DESC LIMIT ?",
                (kind, tag, tag, count))]

    def add(self, kind, tag, data, auto=False):
        with self.db() as con:
            con.execute("BEGIN IMMEDIATE")
            if auto and not con.execute("SELECT 1 FROM prefs WHERE key='mode' AND value='auto'").fetchone():
                return None
            raw = json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False)
            if kind == "配置":
                row = con.execute("SELECT id,body FROM timeline WHERE kind=? ORDER BY id DESC LIMIT 1",
                                  (kind,)).fetchone()
                if row and row["body"] == raw:
                    return row["id"]
            rowid = con.execute("INSERT INTO timeline(kind,tag,observed,body) VALUES(?,?,?,?)",
                                (kind, tag, now(), raw)).lastrowid
            con.execute("""DELETE FROM timeline WHERE kind=? AND id NOT IN
                (SELECT id FROM timeline WHERE kind=? ORDER BY id DESC LIMIT ?)""",
                        (kind, kind, LIMITS[kind]))
            return rowid

    def resolve(self, rowid, note):
        with self.db() as con:
            return con.execute("UPDATE timeline SET solution=? WHERE kind='诊断' AND id=?",
                               (note, rowid)).rowcount

    def review_feedback(self, rowid, outcome):
        if outcome not in ("已改善", "无改善", "更严重"):
            raise ValueError("invalid feedback")
        if not self.path.exists():
            return None
        with self.db() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT tag,body FROM timeline WHERE kind='操作' AND id=?",
                              (rowid,)).fetchone()
            if not row:
                return None
            code = json.loads(row["body"]).get("review")
            if not code:
                return None
            con.execute("UPDATE timeline SET solution=? WHERE kind='操作' AND id=?", (outcome,rowid))
            return row["tag"],code

    def counts(self):
        if not self.path.exists():
            return {}
        with self.db() as con:
            return dict(con.execute("SELECT kind,count(*) FROM timeline GROUP BY kind"))

    def by_id(self, number):
        if not self.path.exists():
            return None
        with self.db() as con:
            row = con.execute("SELECT * FROM timeline WHERE id=?", (number,)).fetchone()
            return dict(row) if row else None

    def delete(self, target):
        with self.db() as con:
            if target == "all":
                con.execute("DELETE FROM prefs")
                con.execute("DELETE FROM timeline")
                return True
            if target in ("budget", "uses"):
                return bool(con.execute("DELETE FROM prefs WHERE key=?", (target,)).rowcount)
            return bool(con.execute("DELETE FROM timeline WHERE id=?", (target,)).rowcount)
