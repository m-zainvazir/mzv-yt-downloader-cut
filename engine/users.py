"""Accounts and log-in sessions (PLAN §18, C3), stored in data/users.db (SQLite).

- Passwords are stored only as scrypt hashes (Python's own hashlib, no extra package).
- A session is a random token in an HttpOnly cookie; only its SHA-256 is stored, so a copy of the
  database can't be used to log in. Sessions last 30 days from the last visit.
- The first admin is created with a command on the server, never from the web:

      python -m engine.users add zain --admin      (inside Docker: docker compose exec app python -m engine.users …)

  That first account gets the id "me", so it takes over the owner's existing list, settings and history.
- Usernames: 2-32 characters, a-z 0-9 . _ - @ (an email address works, for MZV_AUTH=header).
"""
from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import hmac
import re
import secrets
import sqlite3
import sys
import threading
import time
from collections import defaultdict, deque
from pathlib import Path

from .config import DATA_DIR
from .workspaces import OWNER, check_id

USERS_FILE = DATA_DIR / "users.db"
SESSION_DAYS = 30
MIN_PASSWORD = 8
_NAME = re.compile(r"^[a-z0-9][a-z0-9._@-]{1,31}$")
_SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1}


class UserError(ValueError):
    """Something about an account that the person can fix (message says what)."""


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, dklen=32, **_SCRYPT)
    return "scrypt${n}${r}${p}${salt}${digest}".format(
        **_SCRYPT, salt=base64.b64encode(salt).decode(), digest=base64.b64encode(digest).decode())


def check_password(password: str, stored: str) -> bool:
    try:
        kind, n, r, p, salt, digest = stored.split("$")
        if kind != "scrypt":
            return False
        got = hashlib.scrypt(password.encode("utf-8"), salt=base64.b64decode(salt), dklen=32,
                             n=int(n), r=int(r), p=int(p))
        return hmac.compare_digest(got, base64.b64decode(digest))
    except (ValueError, TypeError):
        return False


# Spent on unknown usernames too, so the answer takes as long whether or not the name exists.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(12))


def clean_name(name: str) -> str:
    name = (name or "").strip().lower()
    if not _NAME.match(name):
        raise UserError("Usernames are 2-32 characters: letters, numbers and . _ - @")
    return name


def check_new_password(password: str) -> str:
    if not isinstance(password, str) or len(password) < MIN_PASSWORD:
        raise UserError(f"Passwords need at least {MIN_PASSWORD} characters.")
    if len(password) > 200:
        raise UserError("That password is too long (200 characters at most).")
    return password


def _id_for(name: str, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9_-]+", "-", name.split("@")[0]).strip("-_")[:32] or "user"
    if not re.match(r"^[a-z0-9]", base):
        base = "u" + base
    candidate, n = base, 2
    while candidate in taken or candidate == OWNER:
        candidate, n = f"{base}-{n}", n + 1
    return check_id(candidate)


def _token_key(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class Users:
    def __init__(self, path: Path = USERS_FILE):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock:
            self._db.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL, pw TEXT NOT NULL,
                    admin INTEGER NOT NULL DEFAULT 0, disabled INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS sessions (
                    key TEXT PRIMARY KEY, user TEXT NOT NULL, created REAL NOT NULL, expires REAL NOT NULL);
                CREATE INDEX IF NOT EXISTS sessions_by_user ON sessions(user);
            """)
            self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # ---- accounts
    @staticmethod
    def _public(row: tuple) -> dict:
        return {"id": row[0], "name": row[1], "admin": bool(row[2]), "disabled": bool(row[3]), "created": row[4]}

    def list(self) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT id, name, admin, disabled, created FROM users ORDER BY created").fetchall()
        return [self._public(r) for r in rows]

    def get(self, user_id: str) -> dict | None:
        with self._lock:
            r = self._db.execute("SELECT id, name, admin, disabled, created FROM users WHERE id=?", (user_id,)).fetchone()
        return self._public(r) if r else None

    def by_name(self, name: str) -> dict | None:
        with self._lock:
            r = self._db.execute("SELECT id, name, admin, disabled, created FROM users WHERE name=?",
                                 ((name or "").strip().lower(),)).fetchone()
        return self._public(r) if r else None

    def is_admin(self, user_id: str) -> bool:
        u = self.get(user_id)
        return bool(u and u["admin"] and not u["disabled"])

    def count(self) -> int:
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM users").fetchone()[0]

    def add(self, name: str, password: str, admin: bool = False) -> dict:
        name = clean_name(name)
        check_new_password(password)
        with self._lock:
            if self._db.execute("SELECT 1 FROM users WHERE name=?", (name,)).fetchone():
                raise UserError(f"There's already a user called {name}.")
            taken = {r[0] for r in self._db.execute("SELECT id FROM users")}
            # The first admin takes over the owner's data (the desktop app's list, settings and history).
            first_admin = admin and not self._db.execute("SELECT 1 FROM users WHERE admin=1").fetchone()
            user_id = OWNER if first_admin and OWNER not in taken else _id_for(name, taken)
            self._db.execute("INSERT INTO users (id, name, pw, admin, created) VALUES (?,?,?,?,?)",
                             (user_id, name, hash_password(password), int(admin), time.time()))
            self._db.commit()
        return self.get(user_id)

    def _admins_left_without(self, user_id: str) -> int:
        return self._db.execute("SELECT COUNT(*) FROM users WHERE admin=1 AND disabled=0 AND id<>?",
                                (user_id,)).fetchone()[0]

    def update(self, user_id: str, *, password: str | None = None, admin: bool | None = None,
               disabled: bool | None = None) -> dict:
        with self._lock:
            if not self._db.execute("SELECT 1 FROM users WHERE id=?", (user_id,)).fetchone():
                raise UserError("That user doesn't exist.")
            if (admin is False or disabled) and not self._admins_left_without(user_id):
                raise UserError("Keep at least one admin who can log in.")
            if password is not None:
                self._db.execute("UPDATE users SET pw=? WHERE id=?", (hash_password(check_new_password(password)), user_id))
                self._db.execute("DELETE FROM sessions WHERE user=?", (user_id,))  # log out everywhere
            if admin is not None:
                self._db.execute("UPDATE users SET admin=? WHERE id=?", (int(admin), user_id))
            if disabled is not None:
                self._db.execute("UPDATE users SET disabled=? WHERE id=?", (int(disabled), user_id))
                if disabled:
                    self._db.execute("DELETE FROM sessions WHERE user=?", (user_id,))
            self._db.commit()
        return self.get(user_id)

    def remove(self, user_id: str) -> None:
        with self._lock:
            if not self._admins_left_without(user_id) and self._db.execute(
                    "SELECT 1 FROM users WHERE id=? AND admin=1", (user_id,)).fetchone():
                raise UserError("Keep at least one admin who can log in.")
            self._db.execute("DELETE FROM sessions WHERE user=?", (user_id,))
            self._db.execute("DELETE FROM users WHERE id=?", (user_id,))
            self._db.commit()

    def verify(self, name: str, password: str) -> dict | None:
        """The account, if the name and password match and it isn't disabled."""
        with self._lock:
            r = self._db.execute("SELECT id, pw, disabled FROM users WHERE name=?",
                                 ((name or "").strip().lower(),)).fetchone()
        if not r:
            check_password(password or "", _DUMMY_HASH)
            return None
        if not check_password(password or "", r[1]) or r[2]:
            return None
        return self.get(r[0])

    # ---- sessions
    def new_session(self, user_id: str) -> str:
        token = secrets.token_urlsafe(32)
        now = time.time()
        with self._lock:
            self._db.execute("DELETE FROM sessions WHERE expires < ?", (now,))
            self._db.execute("INSERT INTO sessions VALUES (?,?,?,?)",
                             (_token_key(token), user_id, now, now + SESSION_DAYS * 86400))
            self._db.commit()
        return token

    def session_user(self, token: str | None) -> str | None:
        """Whose session this is (and extend it), or None if it's unknown, expired or the account is disabled."""
        if not token:
            return None
        key, now = _token_key(token), time.time()
        with self._lock:
            r = self._db.execute("SELECT s.user, s.expires, u.disabled FROM sessions s JOIN users u ON u.id = s.user "
                                 "WHERE s.key=?", (key,)).fetchone()
            if not r or r[1] < now or r[2]:
                return None
            if r[1] - now < (SESSION_DAYS - 1) * 86400:  # extend at most once a day
                self._db.execute("UPDATE sessions SET expires=? WHERE key=?", (now + SESSION_DAYS * 86400, key))
                self._db.commit()
        return r[0]

    def end_session(self, token: str | None) -> None:
        if token:
            with self._lock:
                self._db.execute("DELETE FROM sessions WHERE key=?", (_token_key(token),))
                self._db.commit()


class LoginLimiter:
    """At most `tries` failed log-ins per address and per username in `window` seconds."""

    def __init__(self, tries: int = 10, window: float = 15 * 60):
        self.tries, self.window = tries, window
        self._fails: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def _recent(self, key: str, now: float) -> deque:
        q = self._fails[key]
        while q and q[0] < now - self.window:
            q.popleft()
        return q

    def wait_seconds(self, *keys: str) -> int:
        """0 if a log-in may be tried now, else how long until it may."""
        now = time.monotonic()
        with self._lock:
            waits = [int(q[0] + self.window - now) + 1 for k in keys if len(q := self._recent(k, now)) >= self.tries]
        return max(waits, default=0)

    def failed(self, *keys: str) -> None:
        now = time.monotonic()
        with self._lock:
            for k in keys:
                self._recent(k, now).append(now)

    def succeeded(self, *keys: str) -> None:
        with self._lock:
            for k in keys:
                self._fails.pop(k, None)


# ---------------------------------------------------------------- command line

def _ask_password() -> str:
    while True:
        first = getpass.getpass("Password: ")
        if first != getpass.getpass("Same password again: "):
            print("Those don't match. Try again.")
            continue
        try:
            return check_new_password(first)
        except UserError as exc:
            print(exc)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m engine.users", description="Manage the app's log-in accounts.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add", help="add an account (asks for its password)")
    a.add_argument("name")
    a.add_argument("--admin", action="store_true", help="can manage users and server settings")
    a.add_argument("--password-stdin", action="store_true", help="read the password from the first line of input "
                   "(for scripts; normally you're asked twice)")
    sub.add_parser("list", help="list accounts")
    pw = sub.add_parser("password", help="set a new password (logs the account out everywhere)")
    pw.add_argument("name")
    rm = sub.add_parser("remove", help="remove an account")
    rm.add_argument("name")
    for name in ("admin", "not-admin", "disable", "enable"):
        x = sub.add_parser(name, help=f"make an account {name.replace('-', ' ')}" if "admin" in name else f"{name} an account")
        x.add_argument("name")
    args = ap.parse_args(argv)

    users = Users()
    try:
        if args.cmd == "list":
            for u in users.list():
                flags = ", ".join(f for f, on in (("admin", u["admin"]), ("disabled", u["disabled"])) if on)
                print(f"{u['name']}  (id {u['id']}{', ' + flags if flags else ''})")
            if not users.count():
                print("No accounts yet. Add yours with: python -m engine.users add <name> --admin")
            return 0
        if args.cmd == "add":
            clean_name(args.name)
            if users.by_name(args.name):
                raise UserError(f"There's already a user called {args.name.lower()}.")
            password = check_new_password(sys.stdin.readline().rstrip("\r\n")) if args.password_stdin else _ask_password()
            u = users.add(args.name, password, admin=args.admin)
            print(f"Added {u['name']}{' (admin)' if u['admin'] else ''}.")
            return 0
        u = users.by_name(args.name)
        if not u:
            raise UserError(f"No user called {args.name.lower()}.")
        if args.cmd == "password":
            users.update(u["id"], password=_ask_password())
            print(f"Password changed for {u['name']}; they're logged out everywhere.")
        elif args.cmd == "remove":
            users.remove(u["id"])
            print(f"Removed {u['name']}. Their list, settings and history are deleted when the app next starts.")
        else:
            change = {"admin": {"admin": True}, "not-admin": {"admin": False},
                      "disable": {"disabled": True}, "enable": {"disabled": False}}[args.cmd]
            users.update(u["id"], **change)
            print(f"Done: {u['name']} is now {args.cmd.replace('-', ' ')}{'d' if args.cmd in ('disable', 'enable') else ''}.")
        return 0
    except UserError as exc:
        print(exc, file=sys.stderr)
        return 1
    finally:
        users.close()


if __name__ == "__main__":
    raise SystemExit(main())
