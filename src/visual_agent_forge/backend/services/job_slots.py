"""
Visual Agent Forge - Job Slots
==============================
At most `VAF_MAX_PARALLEL_JOBS` agent turns run at once; the next ones wait
in order and say so in their stream (and on the dashboard). One Ollama
serves every model call, so jobs beyond its parallelism would only wait
invisibly inside it, each holding a thread.

The job threads get a pool of their own: they last minutes, and in the
default executor (`asyncio.to_thread`) they took the threads the short calls
need (saving a flow run, an endpoint's DB read), which then stalled the UI.

A sub-agent runs in its caller's slot: the caller's thread only waits for it.
Taking a slot of its own could deadlock (every slot held by a caller waiting
for its sub-agent), so it takes none, only a thread.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import asyncio
import contextvars
from collections import OrderedDict
from collections.abc import AsyncIterator, Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import TypeVar

from visual_agent_forge.config import settings

# Threads per slot: the job and the sub-agents below it (run_sub_agent's
# MAX_DEPTH, 2), each a thread while its caller's thread waits
THREADS_PER_SLOT = 3

T = TypeVar("T")


@dataclass
class QueuedJob:
    """A job waiting for a slot, as the dashboard lists it."""

    job_id: str
    session_id: str
    agent_id: str
    db_path: str
    since: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


# Called with (position in the queue from 1, jobs running) whenever it changes
OnWait = Callable[[int, int], None]


@dataclass
class _Waiter:
    job: QueuedJob
    granted: asyncio.Future
    on_wait: OnWait | None


class JobSlots:
    """The slots and the queue of one server process (module instance `job_slots`)."""

    def __init__(self) -> None:
        self._running: set[str] = set()
        self._waiting: OrderedDict[str, _Waiter] = OrderedDict()
        self._pool: ThreadPoolExecutor | None = None
        self._pool_size = 0

    @property
    def limit(self) -> int:
        return max(1, settings.MAX_PARALLEL_JOBS)

    def running_count(self) -> int:
        return len(self._running)

    def queued(self) -> list[QueuedJob]:
        return [waiter.job for waiter in self._waiting.values()]

    @asynccontextmanager
    async def slot(self, job: QueuedJob, on_wait: OnWait | None = None) -> AsyncIterator[None]:
        """Holds a slot while the block runs; waits for one first when all
        are taken. Cancelling while waiting leaves the queue."""
        if len(self._running) < self.limit and not self._waiting:
            self._running.add(job.job_id)
        else:
            waiter = _Waiter(job, asyncio.get_running_loop().create_future(), on_wait)
            self._waiting[job.job_id] = waiter
            self._report(waiter, len(self._waiting))
            try:
                await waiter.granted
            except asyncio.CancelledError:
                if self._waiting.pop(job.job_id, None) is None:
                    self._release(job.job_id)  # granted in the same moment
                else:
                    self._report_all()
                raise
        try:
            yield
        finally:
            self._release(job.job_id)

    async def run_in_thread(self, func: Callable[[], T]) -> T:
        """Runs a job's blocking body in the job pool (with the caller's
        context variables, like asyncio.to_thread)."""
        context = contextvars.copy_context()
        return await asyncio.get_running_loop().run_in_executor(self._executor(), context.run, func)

    # --- internals ------------------------------------------------------------

    def _release(self, job_id: str) -> None:
        self._running.discard(job_id)
        while self._waiting and len(self._running) < self.limit:
            next_id, waiter = self._waiting.popitem(last=False)
            if waiter.granted.done():  # cancelled meanwhile
                continue
            self._running.add(next_id)
            waiter.granted.set_result(None)
        self._report_all()

    def _report_all(self) -> None:
        for position, waiter in enumerate(self._waiting.values(), 1):
            self._report(waiter, position)

    def _report(self, waiter: _Waiter, position: int) -> None:
        if waiter.on_wait is not None:
            try:
                waiter.on_wait(position, len(self._running))
            except Exception:
                pass  # a stream that cannot be told must not block the queue

    def _executor(self) -> ThreadPoolExecutor:
        # Created on first use and again when the limit changed (tests)
        size = self.limit * THREADS_PER_SLOT
        if self._pool is None or self._pool_size != size:
            if self._pool is not None:
                self._pool.shutdown(wait=False)
            self._pool = ThreadPoolExecutor(max_workers=size, thread_name_prefix="vaf-job")
            self._pool_size = size
        return self._pool


job_slots = JobSlots()


def waiting_text(position: int, running: int) -> str:
    """The notice a waiting job shows in its stream."""
    return (
        f"Waiting for a free place: {running} agent turn{'s' if running != 1 else ''} running "
        f"(VAF_MAX_PARALLEL_JOBS), this one is number {position} in line."
    )

