"""Download history (PLAN §1: kept until you clear it), stored in data/history.db (SQLite).

Each row belongs to a user (PLAN §18, C2). Rows from before users existed belong to the owner ("me"),
the desktop app's only user. Every read and change is limited to one user's rows.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from .config import DATA_DIR

HISTORY_FILE = DATA_DIR / "history.db"
OWNER = "me"  # same as workspaces.OWNER (kept here so history has no import cycle)


def when_text(ts: float, now: float | None = None) -> str:
    d = datetime.fromtimestamp(ts)
    today = datetime.fromtimestamp(now or time.time()).date()
    if d.date() == today:
        return f"Today, {d:%H:%M}"
    if d.date() == today - timedelta(days=1):
        return f"Yesterday, {d:%H:%M}"
    if (today - d.date()).days < 7:
        return f"{d:%a}, {d:%H:%M}"
    return f"{d.day} {d:%b %Y}, {d:%H:%M}"


class History:
    def __init__(self, path: Path = HISTORY_FILE):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock:
            self._db.execute("""CREATE TABLE IF NOT EXISTS downloads (
                id TEXT PRIMARY KEY, video_id TEXT, title TEXT, channel TEXT, kind TEXT, descr TEXT,
                path TEXT, files TEXT, thumbnail TEXT, finished REAL, snapshot TEXT)""")
            self._db.execute("CREATE INDEX IF NOT EXISTS by_video ON downloads(video_id)")
            columns = {r[1] for r in self._db.execute("PRAGMA table_info(downloads)")}
            if "user" not in columns:  # history from before users existed is the owner's
                self._db.execute(f"ALTER TABLE downloads ADD COLUMN user TEXT NOT NULL DEFAULT '{OWNER}'")
            self._db.execute("CREATE INDEX IF NOT EXISTS by_user ON downloads(user, finished)")
            self._db.commit()

    def add(self, rec: dict, user: str = OWNER) -> None:
        with self._lock:
            self._db.execute(
                "INSERT OR REPLACE INTO downloads (id, video_id, title, channel, kind, descr, path, files, thumbnail,"
                " finished, snapshot, user) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (rec["id"], rec["video_id"], rec["title"], rec.get("channel", ""), rec["kind"], rec["desc"],
                 rec["path"], json.dumps(rec.get("files", [])), rec.get("thumbnail", ""), rec["finished"],
                 json.dumps(rec.get("snapshot") or {}), user))
            self._db.commit()

    def _row(self, r: tuple) -> dict:
        return {"id": r[0], "video_id": r[1], "title": r[2], "channel": r[3], "kind": r[4], "desc": r[5],
                "path": r[6], "files": json.loads(r[7] or "[]"), "thumbnail": r[8], "finished": r[9],
                "when": when_text(r[9])}

    _COLUMNS = "id, video_id, title, channel, kind, descr, path, files, thumbnail, finished"

    def list(self, user: str = OWNER, limit: int = 2000) -> list[dict]:
        with self._lock:
            rows = self._db.execute(f"SELECT {self._COLUMNS} FROM downloads WHERE user=? ORDER BY finished DESC LIMIT ?",
                                    (user, limit)).fetchall()
        return [self._row(r) for r in rows]

    def snapshot(self, rec_id: str, user: str = OWNER) -> dict | None:
        with self._lock:
            r = self._db.execute("SELECT snapshot FROM downloads WHERE id=? AND user=?", (rec_id, user)).fetchone()
        return json.loads(r[0]) if r and r[0] else None

    def remove(self, rec_id: str, user: str = OWNER) -> None:
        with self._lock:
            self._db.execute("DELETE FROM downloads WHERE id=? AND user=?", (rec_id, user))
            self._db.commit()

    def clear(self, user: str = OWNER) -> None:
        with self._lock:
            self._db.execute("DELETE FROM downloads WHERE user=?", (user,))
            self._db.commit()

    def users(self) -> set[str]:
        with self._lock:
            return {r[0] for r in self._db.execute("SELECT DISTINCT user FROM downloads")}

    def close(self) -> None:
        with self._lock:
            self._db.close()
