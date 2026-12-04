"""Is YouTube blocking this engine right now? (PLAN §18, C4: the "YouTube is blocking this server" banner.)

Fetching and downloading report each outcome here. A "confirm you're not a bot" refusal marks the engine
as blocked; the next fetch or download that works clears it. Every open tab hears about each change.
"""
from __future__ import annotations

import threading
import time
from typing import Any

from .youtube import is_bot_check


class YouTubeHealth:
    def __init__(self, bus: Any):
        self._bus = bus
        self._lock = threading.Lock()
        self._since: float | None = None

    def public(self) -> dict:
        with self._lock:
            return {"blocked": self._since is not None, "since": self._since}

    def failed(self, message: str) -> None:
        """A fetch or download failed with this message; only YouTube's bot check counts as a block."""
        if not is_bot_check(message or ""):
            return
        with self._lock:
            if self._since is not None:
                return
            self._since = time.time()
        self._bus.publish("youtube", self.public())

    def worked(self) -> None:
        with self._lock:
            if self._since is None:
                return
            self._since = None
        self._bus.publish("youtube", self.public())
