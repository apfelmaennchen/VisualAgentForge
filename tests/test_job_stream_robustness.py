"""Job stream: odd model data or a broken connection must not crash the chat."""

import asyncio

import httpx
from fastapi import FastAPI

from flow_helpers import make_project
from visual_agent_forge.backend.api.v1.endpoints import jobs as jobs_endpoint
from visual_agent_forge.backend.core.job_broadcaster import broadcaster
from visual_agent_forge.backend.core.project_loader import get_current_project
from visual_agent_forge.backend.forge.ollama_agent.phase_telemetry import PhaseTelemetry, PhaseType
from visual_agent_forge.frontend.api_clients.backend_api_client.jobs_client import JobsClient
from visual_agent_forge.schemas.job_stream_event import (
    ErrorEvent,
    JobStreamEventAdapter,
    StopEvent,
    StreamUpdateEvent,
    TurnTelemetrySummary,
)


def test_phase_telemetry_accepts_missing_and_none_metrics():
    cloud_chunk = {"done": True, "load_duration": None, "eval_duration": None, "eval_count": None, "done_reason": None}
    telemetry = PhaseTelemetry.from_ollama_chunk(PhaseType.AGENT_REASONING, "reasoning", cloud_chunk, 1.5, 0.2)
    assert telemetry.gpu_load_sec == 0 and telemetry.eval_tokens == 0 and telemetry.done_reason == "stop"
    local = PhaseTelemetry.from_ollama_chunk(PhaseType.AGENT_REASONING, "r", {"eval_count": 42, "eval_duration": 2e9}, 3.0, 0.1)
    assert local.eval_tokens == 42 and local.gpu_eval_sec == 2.0


class RawObject:
    def __str__(self):
        return "raw-object"


def stream_events(tmp_path, *events, monkeypatch=None):
    app = FastAPI()
    app.include_router(jobs_endpoint.router, prefix="/jobs")
    app.dependency_overrides[get_current_project] = lambda: make_project(tmp_path)

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            async def publish():
                # Publish once the stream listens: a fixed pause lost the
                # event when opening the project database took longer
                for _ in range(500):
                    if broadcaster._subscribers.get("job-x"):
                        break
                    await asyncio.sleep(0.02)
                for event in events:
                    await broadcaster.publish("job-x", event)

            task = asyncio.create_task(publish())
            response = await client.get("/jobs/job-x/stream")
            await task
            return [
                JobStreamEventAdapter.validate_json(line[5:])
                for line in response.text.splitlines()
                if line.startswith("data:")
            ]

    return asyncio.run(scenario())


def test_values_without_json_form_are_sent_as_text(tmp_path):
    stop = StopEvent(telemetry=TurnTelemetrySummary(payload="done", metrics={"chunk": RawObject()}))
    events = stream_events(tmp_path, stop)
    assert isinstance(events[-1], StopEvent)
    assert events[-1].telemetry.metrics == {"chunk": "raw-object"}


def test_unsendable_event_ends_the_stream_cleanly(tmp_path, monkeypatch):
    def broken(event):
        raise ValueError("cannot serialise")

    monkeypatch.setattr(jobs_endpoint, "_serialize_event", broken)
    events = stream_events(tmp_path, StopEvent())
    assert isinstance(events[0], ErrorEvent) and "cannot serialise" in events[0].message
    assert isinstance(events[-1], StopEvent)


def test_broken_connection_becomes_an_error_event():
    def handler(request):
        raise httpx.RemoteProtocolError("peer closed connection without sending complete message body")

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return [event async for event in JobsClient(client, "http://t").stream("job-x")]

    events = asyncio.run(scenario())
    assert len(events) == 1 and isinstance(events[0], ErrorEvent)
    assert "Lost the connection" in events[0].message


# --- following jobs started elsewhere (flow steps shown in the chat) ---------------


def _jobs_app(tmp_path, *jobs):
    from visual_agent_forge.backend.core.database import get_session_by_path
    from visual_agent_forge.backend.models import AgentJob
    from visual_agent_forge.backend.models.chat import Base

    project = make_project(tmp_path)
    db = get_session_by_path(project.db_path)
    Base.metadata.create_all(bind=db.get_bind())
    for job_id, session_id, status in jobs:
        db.add(AgentJob(id=job_id, session_id=session_id, agent_id="writer", status=status))
    db.commit()
    db.close()
    app = FastAPI()
    app.include_router(jobs_endpoint.router, prefix="/api/v1/jobs")
    app.dependency_overrides[get_current_project] = lambda: project
    return app


def _client(app):
    return JobsClient(httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t"), "http://t")


def test_running_job_of_a_session_is_found(tmp_path):

    app = _jobs_app(
        tmp_path,
        ("job-old", "flow-s", "completed"),
        ("job-run", "flow-s", "started"),
        ("job-other", "chat-s", "started"),
    )
    client = _client(app)
    job, err = asyncio.run(client.running_in_session("flow-s"))
    assert err is None and job["id"] == "job-run" and job["agent_id"] == "writer"
    assert asyncio.run(client.running_in_session("idle-s")) == (None, None)


def test_stream_of_an_ended_job_stops_at_once(tmp_path):
    app = _jobs_app(tmp_path, ("job-done", "s", "completed"), ("job-stopped", "s", "cancelled"))
    client = _client(app)

    async def collect(job_id):
        return [event async for event in client.stream(job_id)]

    done = asyncio.run(asyncio.wait_for(collect("job-done"), 5))
    assert len(done) == 1 and isinstance(done[0], StopEvent) and done[0].reason is None
    stopped = asyncio.run(asyncio.wait_for(collect("job-stopped"), 5))
    assert stopped[0].reason == "cancelled"


def test_stream_waits_for_a_job_whose_row_is_not_written_yet(tmp_path):
    """/jobs/run returns the id before the worker writes the job row: a
    client that subscribes at once must get the job's events."""
    app = _jobs_app(tmp_path)
    client = _client(app)

    async def scenario():
        async def publish():
            await asyncio.sleep(0.3)
            await broadcaster.publish("job-new", StopEvent(telemetry=TurnTelemetrySummary(payload="hi")))

        task = asyncio.create_task(publish())
        events = [event async for event in client.stream("job-new")]
        await task
        return events

    events = asyncio.run(asyncio.wait_for(scenario(), 5))
    assert events[-1].telemetry.payload == "hi"


def test_chat_store_attaches_to_a_job_started_elsewhere():
    from visual_agent_forge.frontend.components.chat_ui.session_job_store import SessionJobStore
    from visual_agent_forge.schemas.job_stream_event import StreamUpdateEvent

    class FakeJobs:
        async def stream(self, job_id):
            yield StreamUpdateEvent(steps=[])
            yield StopEvent(telemetry=TurnTelemetrySummary(payload="flow step result"))

    class FakeApi:
        jobs = FakeJobs()

    async def scenario():
        store = SessionJobStore(FakeApi())
        seen = []
        store.subscribe(lambda session_id, state: seen.append((state.status, state.final_answer)))
        state = store.attach("flow-s", "job-1", "writer")
        assert store.attach("flow-s", "job-2", "writer") is state  # one live job per session
        assert store.get_active_job_for_session("flow-s").job_id == "job-1"
        for _ in range(20):
            await asyncio.sleep(0.01)
        return store, seen

    store, seen = asyncio.run(scenario())
    assert seen[-1] == ("finished", "flow step result")
    assert store.get_active_job_for_session("flow-s") is None  # cleaned up after the end


def test_a_slow_reader_keeps_only_the_newest_state_waiting():
    """Every token publishes the whole step list; queued in full they took a
    reader that fell behind (a long read_file result in every copy) to 10 GB.
    A waiting state is replaced by the newer one; an error or the stop is
    never dropped and keeps its place."""
    async def scenario():
        queue = broadcaster.subscribe("job-slow-reader")
        try:
            for n in range(500):
                broadcaster.publish_nowait("job-slow-reader", StreamUpdateEvent(
                    steps=[{"type": "thinking_live", "index": 1, "content": "x" * n}]))
            broadcaster.publish_nowait("job-slow-reader", ErrorEvent(message="boom"))
            broadcaster.publish_nowait("job-slow-reader", StreamUpdateEvent(steps=[]))
            await broadcaster.publish("job-slow-reader", StopEvent())
            assert queue.qsize() == 4
            first = queue.get_nowait()
            assert isinstance(first, StreamUpdateEvent) and first.steps[0].content == "x" * 499
            assert [type(queue.get_nowait()) for _ in range(3)] == [ErrorEvent, StreamUpdateEvent, StopEvent]
        finally:
            broadcaster.unsubscribe("job-slow-reader", queue)

    asyncio.run(scenario())
