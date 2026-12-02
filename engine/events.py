"""Live updates to open tabs via Server-Sent Events.

Worker threads call publish(); each connected tab has an asyncio queue.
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
        self._subs: set[asyncio.Queue] = set()
        self._closed = False

    def attach(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    @property
    def listeners(self) -> int:
        return len(self._subs)

    def publish(self, event: str, data: Any) -> None:
        """Thread-safe: may be called from any thread."""
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        try:
            loop.call_soon_threadsafe(self._fanout, event, payload)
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

    def _fanout(self, event: str, payload: str) -> None:
        for q in list(self._subs):
            if q.qsize() < MAX_BACKLOG:
                q.put_nowait((event, payload))

    async def stream(self, first: Callable[[], list[tuple[str, Any]]] | None = None, is_disconnected=None) -> AsyncIterator[str]:
        """Subscribe first, then send the snapshot from first(), so no update falls in between."""
        if self._closed:
            return
        q: asyncio.Queue = asyncio.Queue()
        self._subs.add(q)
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
            self._subs.discard(q)


def _format(event: str, payload: str) -> str:
    return f"event: {event}\ndata: {payload}\n\n"
