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
from datetime import datetime, timezone
from typing import Any

from app.config import BUSINESS_TZ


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


SAMPLE_DEMO_EVENTS: list[dict[str, Any]] = [
    {
        "client_visit_id": "DEMO-SAMPLE-001",
        "bdm_code": "BDM002",
        "bdm_name": "DEMO · Prakash M",
        "territory": "Madurai",
        "outlet_code": "OA0812",
        "outlet_name": "DEMO · Meenakshi Traders - Branch",
        "outlet_type": "Mobile Specialist",
        "outcome_status": "completed",
        "checkin_status": "location_ambiguous",
        "confirmation_source": "BDM-declared",
        "duration_seconds": 310,
        "promise_status": "Partly",
        "collected_amount_rs": 35000,
        "next_order_units": 6,
        "saved_offline": False,
        "demo": True,
    },
    {
        "client_visit_id": "DEMO-SAMPLE-002",
        "bdm_code": "BDM006",
        "bdm_name": "DEMO · Jegan R",
        "territory": "Thanjavur",
        "outlet_code": "OA0662",
        "outlet_name": "DEMO · Vinayaga Mobile",
        "outlet_type": "Mobile Specialist",
        "outcome_status": "completed",
        "checkin_status": "verified",
        "confirmation_source": "",
        "duration_seconds": 240,
        "promise_status": "Done",
        "collected_amount_rs": 25000,
        "next_order_units": 5,
        "saved_offline": False,
        "demo": True,
    },
    {
        "client_visit_id": "DEMO-SAMPLE-003",
        "bdm_code": "BDM006",
        "bdm_name": "DEMO · Jegan R",
        "territory": "Thanjavur",
        "outlet_code": "OA0080",
        "outlet_name": "DEMO · Chennai Silks Enterprises",
        "outlet_type": "General Trade",
        "outcome_status": "owner_unavailable",
        "checkin_status": "unverifiable",
        "confirmation_source": "",
        "duration_seconds": 45,
        "promise_status": "",
        "collected_amount_rs": 0,
        "next_order_units": 0,
        "saved_offline": False,
        "demo": True,
    },
]


class DemoReplayController:
    """Streams clearly-labelled SAMPLE events in memory only (zero DB writes)."""

    def __init__(self, broadcaster: EventBroadcaster, interval_s: float = 0.8) -> None:
        self._broadcaster = broadcaster
        self._interval_s = interval_s
        self._task: asyncio.Task[None] | None = None
        self.running = False
        self.emitted = 0

    def status(self) -> dict[str, Any]:
        return {"running": self.running, "emitted": self.emitted, "in_memory_only": True}

    async def _runner(self) -> None:
        try:
            for sample in SAMPLE_DEMO_EVENTS:
                if not self.running:
                    break
                ev = dict(sample)
                now = datetime.now(timezone.utc)
                ev["saved_at"] = now.isoformat()
                ev["visit_date"] = now.astimezone(BUSINESS_TZ).strftime("%Y-%m-%d")
                self._broadcaster.publish("visit_saved", ev)
                self.emitted += 1
                await asyncio.sleep(self._interval_s)
        except asyncio.CancelledError:
            pass
        finally:
            self.running = False

    async def start(self) -> dict[str, Any]:
        if self.running and self._task and not self._task.done():
            return self.status()
        self.running = True
        self.emitted = 0
        self._task = asyncio.create_task(self._runner())
        return self.status()

    async def stop(self) -> dict[str, Any]:
        self.running = False
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        return self.status()


def format_sse(event_name: str, data: dict[str, Any]) -> str:
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event_name}\ndata: {body}\n\n"
