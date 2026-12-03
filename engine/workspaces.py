"""Per-person state (PLAN §18, C2): each user has their own list, settings view and live-update channel.

The download queue and history are shared machinery, but every job and history row carries its user,
so people only see, cancel and receive their own (see jobs.py and history.py).

The owner, OWNER ("me"), is the desktop app's only user. Their list and settings stay where they
always were (data/list.json, data/settings.json), so the desktop app needs no migration. Other users
keep theirs in data/users/<id>/. Log-in (C3) decides which user a request belongs to.
"""
from __future__ import annotations

import re
import threading
from pathlib import Path
from typing import Any, Callable

from .config import DATA_DIR
from .events import Channel, EventBus
from .listing import LIST_FILE, ListManager
from .settings import SettingsStore, UserSettings

OWNER = "me"
USERS_DIR = DATA_DIR / "users"
_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")


def check_id(user: str) -> str:
    """User ids are used in folder names, so only a-z, 0-9, _ and - are allowed."""
    if not isinstance(user, str) or not _ID.match(user):
        raise ValueError(f"Not a valid user id: {user!r}")
    return user


def user_dir(user: str) -> Path:
    return USERS_DIR / check_id(user)


class Workspace:
    def __init__(self, user: str, settings: UserSettings, lists: ListManager, channel: Channel):
        self.user, self.settings, self.lists, self.channel = user, settings, lists, channel


class Workspaces:
    """Creates each person's workspace the first time they use the app, and stops them all at exit."""

    def __init__(self, bus: EventBus, base: SettingsStore,
                 make_lists: Callable[[str, Callable[[], Any], Channel, Path], ListManager]):
        self._bus, self._base, self._make_lists = bus, base, make_lists
        self._lock = threading.Lock()
        self._spaces: dict[str, Workspace] = {}
        self._running = False

    def get(self, user: str) -> Workspace:
        check_id(user)
        with self._lock:
            ws = self._spaces.get(user)
            if ws is None:
                if user == OWNER:
                    settings, list_path = UserSettings(self._base), LIST_FILE
                else:
                    folder = user_dir(user)
                    settings = UserSettings(self._base, SettingsStore(folder / "settings.json"))
                    list_path = folder / "list.json"
                channel = self._bus.channel(user)
                ws = Workspace(user, settings, self._make_lists(user, settings.get, channel, list_path), channel)
                self._spaces[user] = ws
                if self._running:
                    ws.lists.start()
            return ws

    def all(self) -> list[Workspace]:
        with self._lock:
            return list(self._spaces.values())

    def start(self) -> None:
        """Called when the engine starts: brings back the owner's list, then starts any created earlier."""
        self.get(OWNER)
        with self._lock:
            self._running = True
            spaces = list(self._spaces.values())
        for ws in spaces:
            ws.lists.start()

    def stop(self) -> None:
        with self._lock:
            self._running = False
            spaces = list(self._spaces.values())
        for ws in spaces:
            ws.lists.stop()

    def drop(self, user: str) -> None:
        """Forget a removed person's workspace (their files are deleted by the caller)."""
        with self._lock:
            ws = self._spaces.pop(user, None)
        if ws:
            ws.lists.stop()

    def resolving(self) -> bool:
        return any(ws.lists.meta()["resolving"] for ws in self.all())
