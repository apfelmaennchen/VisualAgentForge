"""
Visual Agent Forge - Job Broadcaster
====================================
In-process pub/sub for job and flow stream events (one channel per job id
or "flow:<execution_id>").

For jobs, the latest StreamUpdateEvent of a running job is kept and sent
to every new subscriber first, so a client that attaches late (page reload,
switching sessions) sees the current steps, e.g. a pending approval, even
if the job is waiting and publishes nothing new.

A StreamUpdateEvent is a whole state (every step so far), sent on every
token; a subscriber that reads slower than the model writes keeps only the
newest one waiting (SnapshotQueue): queued in full, a read file's text in
every token's copy, they grew to 10 GB and hours of work behind the answer.
"""

from __future__ import annotations

import asyncio
from typing import Any

from visual_agent_forge.schemas.job_stream_event import (
    ErrorEvent,
    StopEvent,
    StreamUpdateEvent,
)


class SnapshotQueue(asyncio.Queue):
    """A subscriber's queue: a StreamUpdateEvent replaces one still waiting
    at its end (the newer state includes the older); every other event (the
    stop, an error, a flow step) is kept, in order."""

    def _put(self, item: Any) -> None:
        waiting = self._queue  # type: ignore[attr-defined]
        if isinstance(item, StreamUpdateEvent) and waiting and isinstance(waiting[-1], StreamUpdateEvent):
            waiting[-1] = item
            return
        super()._put(item)  # type: ignore[misc]


class JobBroadcaster:
    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue]] = {}
        self._latest: dict[str, StreamUpdateEvent] = {}

    def subscribe(self, job_id: str) -> asyncio.Queue:
        queue: asyncio.Queue = SnapshotQueue()
        self._subscribers.setdefault(job_id, set()).add(queue)
        latest = self._latest.get(job_id)
        if latest is not None:
            queue.put_nowait(latest)
        return queue

    def unsubscribe(self, job_id: str, queue: asyncio.Queue) -> None:
        if job_id in self._subscribers:
            self._subscribers[job_id].discard(queue)
            if not self._subscribers[job_id]:
                del self._subscribers[job_id]

    def _remember(self, job_id: str, event_data: Any) -> None:
        if isinstance(event_data, StreamUpdateEvent):
            self._latest[job_id] = event_data
        elif isinstance(event_data, (StopEvent, ErrorEvent)):
            self._latest.pop(job_id, None)

    async def publish(self, job_id: str, event_data: Any) -> None:
        """event_data is usually a JobStreamEvent (pydantic model, see
        visual_agent_forge.schemas.job_stream_event); plain dicts are still
        accepted, /jobs/{id}/stream distinguishes them when sending."""
        self._remember(job_id, event_data)
        for queue in list(self._subscribers.get(job_id, ())):
            await queue.put(event_data)

    def publish_nowait(self, job_id: str, event_data: Any) -> None:
        """Synchronous variant for callers on the event loop that must not
        yield between state change and publish (keeps event order)."""
        self._remember(job_id, event_data)
        for queue in list(self._subscribers.get(job_id, ())):
            queue.put_nowait(event_data)


broadcaster = JobBroadcaster()
