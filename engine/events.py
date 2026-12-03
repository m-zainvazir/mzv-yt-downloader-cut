"""Live updates to open tabs via Server-Sent Events.

Worker threads call publish(); each connected tab has an asyncio queue.
Each tab belongs to a user (PLAN §18, C2): publish(..., user=X) reaches only X's tabs,
publish(...) with no user reaches every tab (engine notices). channel(X) is X's own publisher.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any, AsyncIterator, Callable

KEEPALIVE = 15  # seconds between comment pings
MAX_BACKLOG = 2000
RETRY_MS = 1000  # how soon the tab reconnects after the stream ends (e.g. an engine restart)
_CLOSE = ("", "")  # sentinel: end the stream


class EventBus:
    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._subs: dict[asyncio.Queue, str | None] = {}  # queue -> user it belongs to
        self._closed = False

    def attach(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    @property
    def listeners(self) -> int:
        return len(self._subs)

    def listeners_of(self, user: str) -> int:
        return sum(1 for u in list(self._subs.values()) if u == user)

    def channel(self, user: str) -> "Channel":
        return Channel(self, user)

    def publish(self, event: str, data: Any, user: str | None = None) -> None:
        """Thread-safe: may be called from any thread. user=None sends to every tab."""
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        try:
            loop.call_soon_threadsafe(self._fanout, event, payload, user)
        except RuntimeError:  # loop shutting down
            pass

    def close(self) -> None:
        """Thread-safe: end every open stream so the server can shut down and tabs reconnect elsewhere."""
        self._closed = True
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        try:
            loop.call_soon_threadsafe(self._end_all)
        except RuntimeError:
            pass

    def _end_all(self) -> None:
        for q in list(self._subs):
            q.put_nowait(_CLOSE)

    def _fanout(self, event: str, payload: str, user: str | None = None) -> None:
        for q, owner in list(self._subs.items()):
            if user is not None and owner != user:
                continue
            if q.qsize() < MAX_BACKLOG:
                q.put_nowait((event, payload))

    async def stream(self, first: Callable[[], list[tuple[str, Any]]] | None = None, is_disconnected=None,
                     user: str | None = None) -> AsyncIterator[str]:
        """Subscribe first, then send the snapshot from first(), so no update falls in between.

        user: whose tab this is; it then gets that user's events and the ones sent to everyone.
        """
        if self._closed:
            return
        q: asyncio.Queue = asyncio.Queue()
        self._subs[q] = user
        try:
            yield f"retry: {RETRY_MS}\n\n"
            for event, data in (first() if first else []):
                yield _format(event, json.dumps(data, ensure_ascii=False, separators=(",", ":")))
            while True:
                try:
                    item = await asyncio.wait_for(q.get(), KEEPALIVE)
                    if item is _CLOSE:
                        break
                    event, payload = item
                    yield _format(event, payload)
                except asyncio.TimeoutError:
                    if is_disconnected and await is_disconnected():
                        break
                    yield ": ping\n\n"
        finally:
            self._subs.pop(q, None)


def _format(event: str, payload: str) -> str:
    return f"event: {event}\ndata: {payload}\n\n"


class Channel:
    """One user's publisher: what the list and the queue use to reach only that person's tabs."""

    def __init__(self, bus: EventBus, user: str):
        self.bus, self.user = bus, user

    def publish(self, event: str, data: Any) -> None:
        self.bus.publish(event, data, user=self.user)
