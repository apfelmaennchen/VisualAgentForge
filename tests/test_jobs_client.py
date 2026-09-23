"""Tests for the job start contract (schemas.jobs) and JobsClient.start()."""

import asyncio
import json

import httpx
import pytest
from pydantic import ValidationError

from visual_agent_forge.frontend.api_clients.backend_api_client.jobs_client import (
    JobsClient,
)
from visual_agent_forge.schemas.jobs import JobRequest


def _start(handler, **kwargs):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await JobsClient(client, "http://test").start(**kwargs)

    return asyncio.run(run())


def test_request_dump_is_accepted_by_backend_model():
    req = JobRequest(agent_id="a1", prompt="hi", session_id="s1")
    payload = req.model_dump(mode="json", exclude_none=True)
    assert payload["agent_id"] == "a1"
    assert JobRequest.model_validate(payload) == req


def test_legacy_alias_still_accepted():
    req = JobRequest.model_validate({"agent": "a1", "task": "t1", "session_id": "s1"})
    assert (req.agent_id, req.task_id) == ("a1", "t1")


def test_prompt_and_task_are_mutually_exclusive():
    with pytest.raises(ValidationError):
        JobRequest(agent_id="a1", session_id="s1")
    with pytest.raises(ValidationError):
        JobRequest(agent_id="a1", session_id="s1", prompt="p", task_id="t")


def test_start_sends_validated_payload_and_parses_response():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200, json={"job_id": "job-123", "project_slug": "demo", "status": "started"}
        )

    job_id, err = _start(handler, agent_id="a1", session_id="s1", prompt="hi")
    assert (job_id, err) == ("job-123", None)
    assert seen["url"] == "http://test/api/v1/jobs/run"
    assert seen["body"]["agent_id"] == "a1"
    assert seen["body"]["prompt"] == "hi"


def test_start_rejects_empty_prompt_without_calling_backend():
    def handler(request):
        raise AssertionError("backend must not be called")

    job_id, err = _start(handler, agent_id="a1", session_id="s1", prompt="")
    assert job_id is None
    assert err.startswith("Invalid job request")


def test_start_reports_http_error_status():
    job_id, err = _start(
        lambda r: httpx.Response(404, text="agent not found"),
        agent_id="a1",
        session_id="s1",
        prompt="hi",
    )
    assert job_id is None
    assert "404" in err
