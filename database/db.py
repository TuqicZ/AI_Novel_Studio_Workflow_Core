from __future__ import annotations
import json, sqlite3
from pathlib import Path
from datetime import datetime, timezone
ROOT=Path(__file__).resolve().parents[1]
DB_PATH=ROOT/'database'/'studio.db'
SCHEMA=ROOT/'database'/'schema.sql'
def now(): return datetime.now(timezone.utc).isoformat()


class _ClosingConnection(sqlite3.Connection):
    """让 `with connect(...)` 在退出时真正关闭连接（Windows 上避免文件被占用）。"""

    def __exit__(self, exc_type, exc, tb):
        try:
            return super().__exit__(exc_type, exc, tb)
        finally:
            self.close()


def connect(path:Path=DB_PATH):
    path.parent.mkdir(parents=True, exist_ok=True)
    con=sqlite3.connect(path, factory=_ClosingConnection); con.row_factory=sqlite3.Row; con.execute("PRAGMA foreign_keys=ON"); return con
def init_db(path:Path=DB_PATH):
    with connect(path) as con: con.executescript(SCHEMA.read_text(encoding='utf-8'))
def dumps(v): return json.dumps(v,ensure_ascii=False)
