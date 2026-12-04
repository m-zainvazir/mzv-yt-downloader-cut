"""Is YouTube blocking this engine right now? (PLAN §18, C4: the "YouTube is blocking this server" banner.)

Fetching and downloading report each outcome here. A "confirm you're not a bot" refusal or a "too many
requests" (429) marks the engine as blocked; the next fetch or download that works clears it. Every open
tab hears about each change.
"""
from __future__ import annotations

import threading
import time
from typing import Any

from .youtube import block_reason, friendly_error


class YouTubeHealth:
    def __init__(self, bus: Any, server: bool = False):
        self._bus = bus
        self._lock = threading.Lock()
        self._since: float | None = None
        self._reason: str | None = None
        self.server = server  # on a server, block messages point at the banner (members can't add cookies)

    def public(self) -> dict:
        with self._lock:
            return {"blocked": self._since is not None, "since": self._since, "reason": self._reason}

    def explain(self, message: str) -> str:
        """The readable message for a yt-dlp error, worded for where the engine runs."""
        return friendly_error(message, server=self.server)

    def failed(self, message: str) -> None:
        """A fetch or download failed with this message; only YouTube refusing this address counts as a block."""
        reason = block_reason(message or "")
        if not reason:
            return
        with self._lock:
            if self._since is not None and self._reason == reason:
                return
            self._since = self._since or time.time()
            self._reason = reason
        self._bus.publish("youtube", self.public())

    def worked(self) -> None:
        with self._lock:
            if self._since is None:
                return
            self._since = self._reason = None
        self._bus.publish("youtube", self.public())
