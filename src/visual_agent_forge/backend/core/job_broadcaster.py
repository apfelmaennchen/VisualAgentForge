import asyncio
from typing import Any, Dict, Set

class JobBroadcaster:
    def __init__(self):
        self._subscribers: Dict[str, Set[asyncio.Queue]] = {}

    def subscribe(self, job_id: str) -> asyncio.Queue:
        queue = asyncio.Queue()
        if job_id not in self._subscribers:
            self._subscribers[job_id] = set()
        self._subscribers[job_id].add(queue)
        return queue

    def unsubscribe(self, job_id: str, queue: asyncio.Queue):
        if job_id in self._subscribers:
            self._subscribers[job_id].discard(queue)
            if not self._subscribers[job_id]:
                del self._subscribers[job_id]

    async def publish(self, job_id: str, event_data: Any):
        """event_data is usually a JobStreamEvent (pydantic model, see
        visual_agent_forge.schemas.job_stream_event) — plain dicts are still
        accepted, /jobs/{id}/stream distinguishes them when sending."""
        if job_id in self._subscribers:
            for queue in list(self._subscribers[job_id]):
                await queue.put(event_data)

    def publish_nowait(self, job_id: str, event_data: Any) -> None:
        """Synchronous variant for callers on the event loop that must not
        yield between state change and publish (keeps event order)."""
        for queue in list(self._subscribers.get(job_id, ())):
            queue.put_nowait(event_data)

broadcaster = JobBroadcaster()