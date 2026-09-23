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
                await asyncio.sleep(0.2)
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
