"""Approval gate for sensitive tool calls."""

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI

from flow_helpers import make_project
from visual_agent_forge.backend.forge.ollama_agent import agent_factory
from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import JobExecutionFactory
from visual_agent_forge.backend.forge.tools import ToolExecutor, ollama_tool
from visual_agent_forge.backend.forge.tools.tool_executor import needs_approval
from visual_agent_forge.backend.services import job_service
from visual_agent_forge.backend.services.approval_service import ApprovalDecision, approval_registry
from visual_agent_forge.schemas.job_stream_event import StopEvent, StreamUpdateEvent

CALLS: list[dict] = []


@ollama_tool(requires_approval=True)
def send_letter(to: str, text: str = "") -> str:
    """Sends a letter to a person (test tool with side effects)."""
    CALLS.append({"to": to, "text": text})
    return f"Letter sent to {to}"


@ollama_tool(requires_approval=lambda args: str(args.get("method", "GET")).upper() != "GET")
def request(method: str = "GET") -> str:
    """Pretends to call an API."""
    return f"{method} done"


@ollama_tool()
def harmless(x: int) -> str:
    """Does nothing dangerous."""
    return f"x={x}"


@pytest.fixture(autouse=True)
def reset():
    CALLS.clear()


def decide(approved, comment=None, status=None):
    return lambda tool, args: ApprovalDecision(approved=approved, comment=comment, status=status or ("approved" if approved else "rejected"))


# --- policy ---------------------------------------------------------------------------


def test_needs_approval_rules():
    assert needs_approval(send_letter, "send_letter", {}, None)
    assert not needs_approval(send_letter, "send_letter", {}, {"auto": ["send_letter"]})
    assert needs_approval(request, "request", {"method": "post"}, None)
    assert not needs_approval(request, "request", {"method": "GET"}, None)
    assert not needs_approval(harmless, "harmless", {}, None)
    assert needs_approval(harmless, "harmless", {}, {"require": ["harmless"]})
    assert needs_approval(harmless, "harmless", {}, {"require": ["*"]})


# --- executor ----------------------------------------------------------------------------


def test_without_approver_the_call_is_refused_and_not_executed():
    result = ToolExecutor([send_letter]).execute("send_letter", {"to": "Anna"})
    assert result.is_error and "needs a person's approval" in result and not CALLS


def test_rejection_and_approval():
    asked = []

    def approver(tool, args):
        asked.append((tool, args))
        return ApprovalDecision(approved=False, comment="wrong recipient", status="rejected")

    rejected = ToolExecutor([send_letter], context={"_approve": approver}).execute("send_letter", {"to": "Anna"})
    assert rejected.is_error and "rejected" in rejected and "wrong recipient" in rejected and not CALLS
    assert asked == [("send_letter", {"to": "Anna"})]

    approved = ToolExecutor([send_letter], context={"_approve": decide(True)}).execute("send_letter", {"to": "Anna"})
    assert approved == "Letter sent to Anna" and CALLS == [{"to": "Anna", "text": ""}]

    expired = ToolExecutor([send_letter], context={"_approve": decide(False, status="expired")}).execute("send_letter", {"to": "B"})
    assert "No decision was made in time" in expired


def test_invalid_calls_are_not_put_before_a_person():
    asked = []
    executor = ToolExecutor([send_letter], context={"_approve": lambda t, a: asked.append(a)})
    result = executor.execute("send_letter", {"text": "no recipient"})
    assert result.is_error and "Invalid arguments" in result and not asked


def test_llm_cannot_bring_its_own_approver():
    result = ToolExecutor([send_letter]).execute("send_letter", {"to": "Anna", "_approve": "yes"})
    assert result.is_error and not CALLS


def test_agent_policy_from_context():
    executor = ToolExecutor([harmless, send_letter], context={"_approval_policy": {"require": ["harmless"], "auto": ["send_letter"]}})
    assert "needs a person's approval" in executor.execute("harmless", {"x": 1})
    assert executor.execute("send_letter", {"to": "Anna"}) == "Letter sent to Anna"


def test_registry_decisions():
    pending = approval_registry.register("job-1", "send_letter", {"to": "A"})
    assert not approval_registry.decide("other-job", pending.approval_id, True)
    assert approval_registry.decide("job-1", pending.approval_id, False, " no ")
    assert pending.decision.status == "rejected" and pending.decision.comment == "no"
    assert not approval_registry.decide("job-1", pending.approval_id, True)  # only once
    approval_registry.remove(pending.approval_id)


# --- job worker end to end ------------------------------------------------------------------


class FakeOrchestrator:
    """Stands in for the ReAct loop: calls the sensitive tool once through a
    ToolExecutor with the job's tool context, like the real orchestrator."""

    def __init__(self, tool_context):
        self.executor = ToolExecutor([send_letter], context=tool_context)

    def run_turn_stream(self, turn_index, messages, return_mode):
        yield SimpleNamespace(thinking_delta="I will send the letter.", content_delta=None, phase_type=None, phase_completed=None)
        result = self.executor.execute("send_letter", {"to": "Anna", "text": "Hi"})
        yield SimpleNamespace(
            thinking_delta=None, content_delta=None, phase_type="PhaseType.TOOL_EXECUTION",
            phase_completed=SimpleNamespace(wall_duration=0.1),
            tool_call={"name": "send_letter", "args": {"to": "Anna"}, "result": result},
        )
        return [{"role": "assistant", "content": str(result)}], None


@pytest.fixture
def job(tmp_path, monkeypatch):
    project = make_project(tmp_path)
    project.agents_dir.mkdir(parents=True)
    (project.agents_dir / "writer.md").write_text("---\nname: writer\nmodel: m\n---\nWrite.\n")
    monkeypatch.setattr(
        agent_factory.AgentFactory, "create_from_file",
        lambda self, agent_file_path, tool_context=None, **kw: FakeOrchestrator(tool_context),
    )
    return JobExecutionFactory.resolve_job(project=project, session_id="s1", agent_id="writer", prompt="Send it", isolated=True)


def run_job_with(job_ctx, decider):
    """Runs the job; `decider(pending)` answers once the approval shows up.
    Returns (result, events of the job stream)."""
    from visual_agent_forge.backend.core.job_broadcaster import broadcaster

    async def scenario():
        queue = broadcaster.subscribe(job_ctx.job_id)
        task = asyncio.create_task(job_service.run_agent_worker(job_ctx))
        events = []
        while True:
            event = await asyncio.wait_for(queue.get(), timeout=10)
            events.append(event)
            if isinstance(event, StreamUpdateEvent):
                pending = [s for s in event.steps if s.type == "approval" and s.status == "pending"]
                if pending and decider:
                    await decider(pending[0])
                    decider_done = None  # noqa: F841
            if isinstance(event, StopEvent):
                break
        return await task, events

    return asyncio.run(scenario())


def test_job_waits_for_the_decision_and_records_it(job):
    from visual_agent_forge.backend.api.v1.endpoints import jobs as jobs_endpoint
    from visual_agent_forge.backend.core.project_loader import get_current_project

    app = FastAPI()
    app.include_router(jobs_endpoint.router, prefix="/jobs")
    app.dependency_overrides[get_current_project] = lambda: job.project

    answered = []

    async def via_api(step):
        if answered:
            return
        answered.append(step.approval_id)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            listed = (await client.get("/jobs/approvals")).json()
            assert [a["approval_id"] for a in listed] == [step.approval_id]
            assert listed[0]["args"] == {"to": "Anna", "text": "Hi"}
            wrong = await client.post(f"/jobs/other/approvals/{step.approval_id}", json={"approved": True})
            assert wrong.status_code == 404
            ok = await client.post(f"/jobs/{job.job_id}/approvals/{step.approval_id}", json={"approved": True, "comment": "fine"})
            assert ok.json()["status"] == "approved"

    result, events = run_job_with(job, via_api)
    assert result == "Letter sent to Anna" and CALLS == [{"to": "Anna", "text": "Hi"}]

    final = events[-1].telemetry.steps
    approval = next(s for s in final if s.type == "approval")
    assert (approval.status, approval.comment, approval.tool) == ("approved", "fine", "send_letter")
    # order: thinking, approval, tool
    assert [s.type for s in final][:3] == ["thinking", "approval", "tool"]
    assert approval_registry.pending() == []

    # the decision is part of the saved turn (audit trail)
    from visual_agent_forge.backend.core.database import get_session_by_path
    from visual_agent_forge.backend.models.chat import SessionMessage

    db = get_session_by_path(job.project.db_path)
    try:
        saved = json.loads(db.query(SessionMessage).filter(SessionMessage.role == "assistant").one().steps_json)
    finally:
        db.close()
    assert any(s["type"] == "approval" and s["status"] == "approved" for s in saved)


def test_rejected_and_expired_calls_do_not_run(job, monkeypatch):
    async def reject(step):
        approval_registry.decide(job.job_id, step.approval_id, False, "not now")

    result, _ = run_job_with(job, reject)
    assert "rejected" in result and "not now" in result and not CALLS

    monkeypatch.setattr(job_service.settings, "APPROVAL_TIMEOUT_SECONDS", 0.3)
    job.job_id = job.job_id + "-2"
    result, events = run_job_with(job, None)
    assert "No decision was made in time" in result and not CALLS
    assert next(s for s in events[-1].telemetry.steps if s.type == "approval").status == "expired"


def test_late_subscribers_see_the_pending_approval():
    from visual_agent_forge.backend.core.job_broadcaster import JobBroadcaster

    b = JobBroadcaster()

    async def scenario():
        await b.publish("j", StreamUpdateEvent(steps=[]))
        late = b.subscribe("j")
        first = late.get_nowait()
        await b.publish("j", StopEvent())
        after_stop = b.subscribe("j")
        return first, after_stop.empty()

    first, empty = asyncio.run(scenario())
    assert isinstance(first, StreamUpdateEvent) and empty
