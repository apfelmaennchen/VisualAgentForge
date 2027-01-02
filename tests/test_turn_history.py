"""A turn's steps are saved while it runs: a cancelled or failed turn keeps
the tool calls it made, and every tool call lands in the append-only
tool_calls log."""

import asyncio
import json
import sqlite3
import threading
import time
from types import SimpleNamespace

import pytest

from flow_helpers import make_project
from visual_agent_forge.backend.core import database
from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.forge.ollama_agent import agent_factory
from visual_agent_forge.backend.forge.ollama_agent.history_to_ollama_messages import history_to_ollama_messages
from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import resolve_job
from visual_agent_forge.backend.forge.tools import ToolExecutor, ollama_tool
from visual_agent_forge.backend.models import SessionMessage, ToolCallLog
from visual_agent_forge.backend.services import job_service
from visual_agent_forge.backend.services.approval_service import ApprovalDecision
from visual_agent_forge.backend.services.db_services import (
    clear_session_history,
    get_ui_session_history,
    interrupt_running_messages,
    model_history,
    save_user_prompt_turn,
    start_assistant_message,
)
from visual_agent_forge.schemas.job_stream_event import StreamUpdateEvent

DELETED: list[str] = []


@ollama_tool()
def delete_mail(email_id: str) -> str:
    """Deletes one email (test tool with side effects)."""
    DELETED.append(email_id)
    return f"Deleted {email_id}"


@ollama_tool(requires_approval=True)
def send_letter(to: str) -> str:
    """Sends a letter (needs approval)."""
    return f"Sent to {to}"


@pytest.fixture(autouse=True)
def reset():
    DELETED.clear()


def tool_event(name, args, result):
    return SimpleNamespace(
        thinking_delta=None, content_delta=None, phase_type="PhaseType.TOOL_EXECUTION",
        phase_completed=SimpleNamespace(wall_duration=0.01),
        tool_call={"name": name, "args": args, "result": result},
    )


class DeletingOrchestrator:
    """Deletes mails one by one like the real ReAct loop would, then keeps
    'thinking' (blocks on `gate`) or fails, as the test asks."""

    gate: threading.Event | None = None
    fail_after: int | None = None
    model = "m"
    options = {"num_ctx": 16000, "think": False}
    seen_messages: list = []

    def __init__(self, tool_context):
        self.executor = ToolExecutor([delete_mail], context=tool_context)

    def run_turn_stream(self, turn_index, messages):
        DeletingOrchestrator.seen_messages = messages
        yield SimpleNamespace(thinking_delta="Deleting the mails.", content_delta=None, phase_type=None, phase_completed=None)
        for n in range(1, 4):
            result = self.executor.execute("delete_mail", {"email_id": str(n)})
            yield tool_event("delete_mail", {"email_id": str(n)}, result)
            if self.fail_after == n:
                raise RuntimeError("model crashed")
        if self.gate is not None:
            self.gate.wait(10)  # the model keeps going until the user stops it
            yield SimpleNamespace(thinking_delta=None, content_delta="late", phase_type=None, phase_completed=None)
        yield SimpleNamespace(thinking_delta=None, content_delta="All deleted.", phase_type=None, phase_completed=None)
        return [{"role": "assistant", "content": "All deleted."}], None


@pytest.fixture
def project(tmp_path, monkeypatch):
    project = make_project(tmp_path)
    project.agents_dir.mkdir(parents=True)
    (project.agents_dir / "cleaner.md").write_text("---\nname: cleaner\nmodel: m\n---\nClean up.\n")
    monkeypatch.setattr(
        agent_factory.AgentFactory, "create_from_file",
        lambda self, agent_file_path, tool_context=None, **kw: DeletingOrchestrator(tool_context),
    )
    DeletingOrchestrator.gate = None
    DeletingOrchestrator.fail_after = None
    return project


def make_job(project, isolated=True):
    return resolve_job(
        project=project, session_id="s1", agent_id="cleaner", prompt="Delete my mails", isolated=isolated
    )


def assistant_messages(project):
    with get_session_by_path(project.db_path) as db:
        return [
            (m.status, json.loads(m.steps_json or "[]"), m.content)
            for m in db.query(SessionMessage).filter(SessionMessage.role == "assistant").order_by(SessionMessage.id)
        ]


def wait_for(check, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(0.05)
    raise AssertionError("condition not reached")


def test_cancelled_turn_keeps_the_tool_calls_it_made(project):
    DeletingOrchestrator.gate = threading.Event()
    job = make_job(project)
    from visual_agent_forge.backend.core.job_broadcaster import broadcaster

    async def scenario():
        queue = broadcaster.subscribe(job.job_id)
        task = asyncio.create_task(job_service.run_agent_worker(job))
        while True:
            event = await asyncio.wait_for(queue.get(), timeout=10)
            if isinstance(event, StreamUpdateEvent) and sum(s.type == "tool" for s in event.steps) == 3:
                break
        # saved while running, not only at the end
        status, steps, _ = wait_for(lambda: next(
            (m for m in assistant_messages(project) if sum(s["type"] == "tool" for s in m[1]) == 3), None
        ))
        assert status == "running"
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        DeletingOrchestrator.gate.set()

    asyncio.run(scenario())
    status, steps, _ = wait_for(lambda: next((m for m in assistant_messages(project) if m[0] != "running"), None))
    assert status == "cancelled" and DELETED == ["1", "2", "3"]
    assert [s["type"] for s in steps] == ["thinking", "tool", "tool", "tool", "content", "notice"]
    notice = steps[-1]
    assert notice["status"] == "cancelled" and "3 tool calls had been made" in notice["content"]

    with get_session_by_path(project.db_path) as db:
        history = get_ui_session_history(db, "s1")
        # found by job id although the turn never got its full telemetry
        assert get_ui_session_history(db, "s1", job_id=job.job_id)[0]["status"] == "cancelled"
    assert history[-1]["status"] == "cancelled"


def test_failed_turn_is_closed_with_the_error(project):
    DeletingOrchestrator.fail_after = 2
    job = make_job(project)
    with pytest.raises(RuntimeError):
        asyncio.run(job_service.run_agent_worker(job))
    [(status, steps, _)] = assistant_messages(project)
    assert status == "error" and DELETED == ["1", "2"]
    assert [s["type"] for s in steps] == ["thinking", "tool", "tool", "notice"]
    assert "model crashed" in steps[-1]["content"] and "2 tool calls" in steps[-1]["content"]


def test_completed_turn_updates_the_running_message(project):
    job = make_job(project)
    assert asyncio.run(job_service.run_agent_worker(job)) == "All deleted."
    [(status, steps, content)] = assistant_messages(project)
    assert status == "completed" and content == "All deleted."
    assert [s["type"] for s in steps] == ["thinking", "tool", "tool", "tool", "content"]


def test_the_next_turn_knows_what_the_stopped_turn_did(project):
    DeletingOrchestrator.fail_after = 1
    with pytest.raises(RuntimeError):
        asyncio.run(job_service.run_agent_worker(make_job(project, isolated=False)))
    DeletingOrchestrator.fail_after = None
    asyncio.run(job_service.run_agent_worker(make_job(project, isolated=False)))

    sent = history_to_ollama_messages(DeletingOrchestrator.seen_messages)
    assert [m["role"] for m in sent] == ["user", "assistant", "tool", "assistant", "user"]
    assert sent[1]["tool_calls"][0]["function"] == {"name": "delete_mail", "arguments": {"email_id": "1"}}
    assert "Stopped by an error" in sent[3]["content"] and "1 tool call had been made" in sent[3]["content"]


def test_model_history_skips_running_turns():
    messages = [
        {"role": "user", "content": "a"},
        {"role": "assistant", "status": "running", "steps": [{"type": "tool", "name": "x"}]},
        {"role": "assistant", "status": "cancelled", "steps": [{"type": "notice", "content": "Stopped"}]},
    ]
    assert model_history(messages) == [
        messages[0],
        {"role": "assistant", "status": "cancelled", "steps": [{"type": "content", "content": "[Stopped]"}]},
    ]


def test_running_turns_of_an_ended_process_become_interrupted(tmp_path):
    db_path = tmp_path / "p.db"
    with get_session_by_path(db_path) as db:
        turn_id = save_user_prompt_turn(db, "s1", 1, "go")
        start_assistant_message(db, turn_id, telemetry={"job_id": "j1"})
        assert interrupt_running_messages(db) == 1
        [assistant] = [m for m in get_ui_session_history(db, "s1") if m["role"] == "assistant"]
    assert assistant["status"] == "interrupted"
    assert assistant["steps"][-1]["type"] == "notice" and "No tool had been called" in assistant["steps"][-1]["content"]


def test_old_databases_get_the_status_column(tmp_path):
    db_path = tmp_path / "old.db"
    con = sqlite3.connect(db_path)
    con.executescript("""
        CREATE TABLE session_turns (id INTEGER PRIMARY KEY, session_id VARCHAR NOT NULL,
            turn_index INTEGER NOT NULL, created_at DATETIME NOT NULL, telemetry_json TEXT);
        CREATE TABLE session_messages (id INTEGER PRIMARY KEY, turn_id INTEGER NOT NULL,
            step_index INTEGER NOT NULL, role VARCHAR NOT NULL, content TEXT, steps_json TEXT);
        INSERT INTO session_turns VALUES (1, 's1', 1, '2026-01-01 00:00:00', NULL);
        INSERT INTO session_messages VALUES (1, 1, 1, 'assistant', 'old answer', '[]');
    """)
    con.commit()
    con.close()
    database._engine_cache.pop(str(db_path), None)
    with get_session_by_path(db_path) as db:
        [message] = get_ui_session_history(db, "s1")
    assert (message["content"], message["status"]) == ("old answer", "completed")


# --- tool call log ------------------------------------------------------------------------


def test_executor_logs_every_call():
    entries = []
    executor = ToolExecutor([delete_mail, send_letter], context={
        "_tool_log": entries.append,
        "_approve": lambda tool, args, reason=None: ApprovalDecision(approved=False, status="rejected"),
    })
    executor.execute("delete_mail", {"email_id": "7", "_session_id": "spoofed"})
    executor.execute("send_letter", {"to": "Anna"})
    executor.execute("nope", {})
    executor.execute("delete_mail", "{not json")

    assert [(e["tool"], e["approval"], e["executed"], e["is_error"]) for e in entries] == [
        ("delete_mail", None, True, False),
        ("send_letter", "rejected", False, True),
        ("nope", None, False, True),
        ("delete_mail", None, False, True),
    ]
    assert entries[0]["args"] == {"email_id": "7"} and entries[0]["result"] == "Deleted 7"
    assert all(e["duration"] >= 0 and e["started_at"] for e in entries)


def test_a_failing_log_does_not_change_the_call():
    def broken(entry):
        raise OSError("disk full")

    assert ToolExecutor([delete_mail], context={"_tool_log": broken}).execute("delete_mail", {"email_id": "1"}) == "Deleted 1"


def test_job_tool_calls_are_logged_and_survive_clearing_the_session(project):
    DeletingOrchestrator.fail_after = 2
    job = make_job(project)
    with pytest.raises(RuntimeError):
        asyncio.run(job_service.run_agent_worker(job))

    with get_session_by_path(project.db_path) as db:
        clear_session_history(db, "s1")
        rows = db.query(ToolCallLog).order_by(ToolCallLog.id).all()
        assert [(r.tool, json.loads(r.args_json), r.executed, r.result) for r in rows] == [
            ("delete_mail", {"email_id": "1"}, True, "Deleted 1"),
            ("delete_mail", {"email_id": "2"}, True, "Deleted 2"),
        ]
        assert {(r.session_id, r.job_id, r.agent_id) for r in rows} == {("s1", job.job_id, "cleaner")}


def test_known_model_errors_are_explained():
    import ollama

    from visual_agent_forge.backend.services.job_service import explain_error

    assert "'ollama signin'" in explain_error(ollama.ResponseError("Unauthorized", 401))
    assert "no chat model" in explain_error(ollama.ResponseError('"qwen3-embedding:0.6b" does not support chat', 400))
    assert "pull it" in explain_error(ollama.ResponseError('model "x" not found, try pulling it first', 404))
    routed = explain_error(ollama.ResponseError("model 'x' not found; not in Ollama (http://localhost:11434) "
                                                "nor in the router's file router.toml (its models: a)", 404))
    assert "check the agent's model against the router's file" in routed
    assert explain_error(RuntimeError("something else")) is None
