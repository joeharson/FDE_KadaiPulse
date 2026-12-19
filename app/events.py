"""In-process Server-Sent Events (SSE) broadcaster (single-process only).

Uses Python stdlib asyncio only — zero new runtime dependencies.
Thread-safe publish() so sync FastAPI POST handlers running in worker threads
safely deliver events to async SSE subscribers on the main event loop.

LIMITATION: Because subscribers live in process memory, this works with a
single uvicorn worker only. Multi-worker deployments would need shared pub/sub
(e.g. Redis) or DB polling. The frontend falls back to 5-second HTTP polling
whenever the SSE stream drops.
"""
from __future__ import annotations

import asyncio
import json
import threading
from typing import Any


class EventBroadcaster:
    def __init__(self, max_queue_size: int = 100) -> None:
        self._lock = threading.Lock()
        self._subscribers: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]] = []
        self._max_queue_size = max_queue_size

    def subscribe(self) -> tuple[asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]:
        loop = asyncio.get_running_loop()
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=self._max_queue_size)
        sub = (loop, q)
        with self._lock:
            self._subscribers.append(sub)
        return sub

    def unsubscribe(self, sub: tuple[asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]) -> None:
        with self._lock:
            if sub in self._subscribers:
                self._subscribers.remove(sub)

    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subscribers)

    def publish(self, event_name: str, data: dict[str, Any]) -> int:
        """Broadcast an event from either a sync worker thread or async task.

        Returns the number of subscriber loops scheduled.
        """
        payload = {"event": event_name, "data": data}
        with self._lock:
            subs = list(self._subscribers)

        delivered = 0
        for loop, q in subs:
            if loop.is_closed():
                continue

            def _put(queue: asyncio.Queue[dict[str, Any]] = q, item: dict[str, Any] = payload) -> None:
                if queue.full():
                    try:
                        queue.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                try:
                    queue.put_nowait(item)
                except asyncio.QueueFull:
                    pass

            try:
                loop.call_soon_threadsafe(_put)
                delivered += 1
            except RuntimeError:
                pass
        return delivered


def format_sse(event_name: str, data: dict[str, Any]) -> str:
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event_name}\ndata: {body}\n\n"
