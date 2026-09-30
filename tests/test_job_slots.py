"""Job slots: at most VAF_MAX_PARALLEL_JOBS agent turns at once, the next
ones wait in order; a sub-agent runs in its caller's slot; job threads have
a pool of their own."""

import asyncio
import threading
import time
from types import SimpleNamespace

import pytest

from visual_agent_forge.backend.core.job_broadcaster import broadcaster
from visual_agent_forge.backend.forge.tools.library.run_sub_agent import MAX_DEPTH
from visual_agent_forge.backend.forge.tools.run_async_sync import run_async_sync
from visual_agent_forge.backend.services import job_service
from visual_agent_forge.backend.services import job_slots as slots_module
from visual_agent_forge.backend.services.job_slots import JobSlots, QueuedJob
from visual_agent_forge.config import settings


@pytest.fixture
def limit(monkeypatch):
    def set_limit(value):
        monkeypatch.setattr(settings, "MAX_PARALLEL_JOBS", value)
    return set_limit


def job(job_id):
    return QueuedJob(job_id=job_id, session_id="s", agent_id="a", db_path="db")


def test_more_jobs_than_slots_wait_in_order(limit):
    limit(2)
    slots = JobSlots()
    started, positions, busy, peak = [], {}, [0], [0]

    async def run(job_id):
        async with slots.slot(job(job_id), on_wait=lambda p, r: positions.setdefault(job_id, []).append((p, r))):
            started.append(job_id)
            busy[0] += 1
            peak[0] = max(peak[0], busy[0])
            await asyncio.sleep(0.05)
            busy[0] -= 1

    async def main():
        await asyncio.gather(*(run(f"j{i}") for i in range(5)))

    asyncio.run(main())
    assert started == ["j0", "j1", "j2", "j3", "j4"]
    assert peak[0] == 2
    assert positions["j2"][0] == (1, 2) and positions["j4"][0] == (3, 2)
    assert positions["j4"][-1] == (1, 2)  # moved up while it waited
    assert "j0" not in positions  # a free slot: no waiting
    assert slots.running_count() == 0 and slots.queued() == []


def test_a_cancelled_job_leaves_the_queue(limit):
    limit(1)
    slots = JobSlots()
    started = []

    async def run(job_id, hold=0.1):
        async with slots.slot(job(job_id)):
            started.append(job_id)
            await asyncio.sleep(hold)

    async def main():
        first = asyncio.create_task(run("first"))
        await asyncio.sleep(0)
        waiting = asyncio.create_task(run("waiting"))
        last = asyncio.create_task(run("last"))
        await asyncio.sleep(0.02)
        assert [q.job_id for q in slots.queued()] == ["waiting", "last"]
        waiting.cancel()
        await asyncio.gather(first, last)
        with pytest.raises(asyncio.CancelledError):
            await waiting

    asyncio.run(main())
    assert started == ["first", "last"]
    assert slots.running_count() == 0


def test_threads_per_slot_cover_the_sub_agent_depth():
    """Every job of a chain (caller and nested sub-agents) holds a thread."""
    assert slots_module.THREADS_PER_SLOT >= MAX_DEPTH + 1


# --- through run_agent_worker ---------------------------------------------------------------------

class FakeRun:
    """Stands in for AgentJobRun: its body runs in the job thread."""

    bodies: dict = {}

    def __init__(self, job_ctx, loop, cancel_event):
        self.ctx, self.loop, self.cancel_event = job_ctx, loop, cancel_event

    def execute(self):
        return self.bodies[self.ctx.job_id](self)


def ctx(job_id, nested=False):
    return SimpleNamespace(job_id=job_id, session_id=f"s-{job_id}", agent_id="a", nested=nested,
                           project=SimpleNamespace(db_path="db"))


@pytest.fixture
def fake_runs(monkeypatch, limit):
    monkeypatch.setattr(job_service, "AgentJobRun", FakeRun)
    monkeypatch.setattr(job_service, "job_slots", JobSlots())
    FakeRun.bodies = {}
    return FakeRun.bodies


def test_a_sub_agent_runs_in_its_callers_slot(fake_runs, limit):
    """With one slot, a caller waiting for its sub-agent must not block it."""
    limit(1)
    threads = []

    def caller(run):
        threads.append(threading.current_thread().name)
        return "caller + " + run_async_sync(job_service.run_agent_worker(ctx("sub", nested=True)),
                                           run.loop, run.cancel_event)

    def sub(run):
        threads.append(threading.current_thread().name)
        return "sub"

    fake_runs.update(caller=caller, sub=sub)

    async def main():
        return await asyncio.wait_for(job_service.run_agent_worker(ctx("caller")), 5)

    assert asyncio.run(main()) == "caller + sub"
    assert all(name.startswith("vaf-job") for name in threads)


def test_a_waiting_job_says_so_in_its_stream(fake_runs, limit):
    limit(1)
    release = threading.Event()
    fake_runs.update(busy=lambda run: release.wait(5) and "busy", next=lambda run: "next")

    async def main():
        queue = broadcaster.subscribe("next")
        try:
            busy = asyncio.create_task(job_service.run_agent_worker(ctx("busy")))
            await asyncio.sleep(0.05)
            waiting = asyncio.create_task(job_service.run_agent_worker(ctx("next")))
            event = await asyncio.wait_for(queue.get(), 2)
            release.set()
            return event, await busy, await waiting
        finally:
            broadcaster.unsubscribe("next", queue)

    event, busy, waiting = asyncio.run(main())
    notice = event.steps[0]
    assert notice.type == "notice" and notice.status == "queued"
    assert "1 agent turn running" in notice.content and "number 1 in line" in notice.content
    assert (busy, waiting) == ("busy", "next")


def test_stopping_a_waiting_job_never_starts_it(fake_runs, limit, monkeypatch):
    limit(1)
    release = threading.Event()
    ran = []
    fake_runs.update(busy=lambda run: release.wait(5), next=lambda run: ran.append("next"))
    monkeypatch.setattr(job_service, "_record_cancelled", lambda job_ctx: None)

    async def main():
        busy = asyncio.create_task(job_service.run_agent_worker(ctx("busy")))
        await asyncio.sleep(0.05)
        waiting = asyncio.create_task(job_service.run_agent_worker(ctx("next")))
        await asyncio.sleep(0.05)
        job_service.RUNNING_TASKS["next"].cancel()  # what POST /jobs/{id}/cancel does
        with pytest.raises(asyncio.CancelledError):
            await waiting
        release.set()
        await busy

    start = time.monotonic()
    asyncio.run(main())
    assert ran == [] and time.monotonic() - start < 5
