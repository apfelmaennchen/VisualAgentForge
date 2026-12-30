"""The run record: what happened in a flow run, put together from the run,
the agent turns of its session history and the tool call log, written into
the run's work folder when the run ends and on request."""

import asyncio
import time
from datetime import datetime, timezone

import httpx
import pytest
from fastapi import FastAPI

from flow_helpers import make_project
from visual_agent_forge.backend.api.v1.endpoints import flows as flows_endpoint
from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.core.project_loader import get_current_project
from visual_agent_forge.backend.services.db_services import (
    complete_turn_history,
    save_user_prompt_turn,
    start_assistant_message,
)
from visual_agent_forge.backend.services.flows import run_record
from visual_agent_forge.backend.services.flows.flow_executor_service import FlowExecutorService
from visual_agent_forge.backend.services.flows.flow_run_manager import FlowRunManager
from visual_agent_forge.backend.services.flows.step_handlers import BaseStepHandler
from visual_agent_forge.backend.services.tool_call_log import write_tool_call
from visual_agent_forge.schemas.flow_runs import FlowRunState, FlowRunStatus, StepRunState, StepRunStatus
from visual_agent_forge.schemas.flows import StepType

FLOW_MD = """---
name: Zeugnis kurz
steps:
  - id: teilen
    type: tool
    tool: split_text
    inputs:
      text: "{{ inputs.zeugnis }}"
      by: sentence
  - id: bewerten
    type: agent
    agent_id: zeugnis_pruefer
    task_id: zeugnis_satz_bewerten
    inputs:
      satz: "{{ steps.teilen.parts[0].text }}"
  - id: vor
    type: decision
    state: "{{ inputs.zeugnis }}"
    questions:
      note:
        type: score
        instructions: Welche Note?
        criteria: [Note 6, Note 5, Note 4, Note 3, Note 2, Note 1]
---
"""


class TurnWritingAgent(BaseStepHandler):
    """Writes what the job worker writes for an agent step: a turn with the
    run id in its telemetry, and the tool calls in the log."""

    async def execute(self, step, step_index, context, resolved_inputs):
        job = "job-1234"
        state = context.step_state(step)
        state.job_id, state.model = job, "gemma4:26b"
        ids = {"job_id": job, "agent_id": "zeugnis_pruefer", "task_id": "zeugnis_satz_bewerten",
               "flow_exec_id": context.run.execution_id}
        db = get_session_by_path(context.project.db_path)
        try:
            turn = save_user_prompt_turn(db, f"{context.session_id}/bewerten", 0,
                                         f"Gib diesem Satz eine Note: {resolved_inputs['satz']}")
            message = start_assistant_message(db, turn, ids)
            steps = [{"type": "thinking", "content": "Ohne stets: eine Note schlechter."},
                     {"type": "tool", "name": "load_skill_profile", "args": {"skill_name": "zeugnis_leistung"},
                      "result": "# Leistung bewerten"},
                     {"type": "content", "content": '{"note": 3, "grund": "ohne stets"}'}]
            complete_turn_history(db, turn, steps, {
                **ids, "model": "gemma4:26b", "turn_index": 0, "options": {"num_ctx": 16384},
                "phases": [{"name": "call", "prompt_tokens": 1200, "eval_tokens": 30, "gpu_prefill_sec": 0.5,
                            "gpu_eval_sec": 1.0, "gpu_load_sec": 4.0},
                           {"name": "json", "prompt_tokens": 1300, "eval_tokens": 12, "gpu_prefill_sec": 0.75,
                            "gpu_eval_sec": 0.4}]}, message)
            for tool, approval in (("load_skill_profile", None), ("smtp_send_email", "rejected")):
                write_tool_call(db, {"started_at": datetime.now(timezone.utc), "tool": tool,
                                     "args": {"x": "y | z"}, "approval": approval, "executed": approval is None,
                                     "result": "ok", "job_id": job, "flow_exec_id": context.run.execution_id,
                                     "session_id": context.session_id})
        finally:
            db.close()
        return {"note": 3, "grund": "ohne stets"}


class Decision(BaseStepHandler):
    async def execute(self, step, step_index, context, resolved_inputs):
        return {"note": {"score": 3.0, "level": "Note 3", "confidence": 0.91,
                         "probabilities": {"Note 3": 0.93}}}


@pytest.fixture
def env(tmp_path, monkeypatch):
    project = make_project(tmp_path)
    (tmp_path / "flows").mkdir()
    (tmp_path / "flows" / "kurz.md").write_text(FLOW_MD, encoding="utf-8")
    executor = FlowExecutorService()
    executor.register_custom_handler(StepType.AGENT, TurnWritingAgent())
    executor.register_custom_handler(StepType.DECISION, Decision())
    manager = FlowRunManager(executor=executor)
    monkeypatch.setattr(flows_endpoint, "manager", manager)
    app = FastAPI()
    app.include_router(flows_endpoint.router, prefix="/flows")
    app.dependency_overrides[get_current_project] = lambda: project
    return app, manager, project


def run_flow(app, manager):
    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            started = await c.post("/flows/kurz/run", json={
                "inputs": {"zeugnis": "Sie arbeitete sorgfältig. Ihr Verhalten war einwandfrei."},
                "skip_checks": True})
            run_id = started.json()["execution_id"]
            while manager.is_active(run_id):
                await asyncio.sleep(0.01)
            record = await c.post(f"/flows/executions/{run_id}/record")
            missing = await c.post("/flows/executions/nope/record")
            return run_id, record, missing

    return asyncio.run(scenario())


def test_a_finished_run_leaves_its_record_in_the_work_folder(env):
    app, manager, project = env
    run_id, record, missing = run_flow(app, manager)
    assert record.status_code == 200 and missing.status_code == 404
    body = record.json()
    run = asyncio.run(manager.get(project, run_id))
    assert run.status is FlowRunStatus.COMPLETED
    # Written when the run ended, in its work folder; the request rewrote it
    assert body["path"] == f"{run.session_id}/run_record_{run_id[:8]}.md"
    saved = (project.workbench_dir / body["path"]).read_text(encoding="utf-8")
    markdown = body["markdown"]
    assert saved.split("| Record made |")[0] == markdown.split("| Record made |")[0]

    assert markdown.startswith("# Run record: Zeugnis kurz\n")
    assert f"| Run | `{run_id}` |" in markdown and "| Status | **completed** |" in markdown
    assert "- 3 step(s), 1 agent call(s) with `gemma4:26b`" in markdown
    assert "- 3 tool call(s), 1 with an approval decision" in markdown
    # The agent step: what it was told, its thinking, its tool calls with approvals, its answer
    agent = markdown.split("### 2. `bewerten`")[1].split("### 3.")[0]
    assert "model `gemma4:26b`, agent `zeugnis_pruefer`, task `zeugnis_satz_bewerten`, 2 model call(s)" in agent
    assert "2,500 tokens in, 42 out" in agent and "num_ctx" in agent
    # Over all calls: 2,500 tokens in 1.25 s, 42 in 1.4 s; a load above half a second named
    assert "- Speed: prefill 2,000 tokens/s (1.2 s), generation 30.0 tokens/s (1.4 s), model load 4.0 s" in agent
    assert "Gib diesem Satz eine Note: Sie arbeitete sorgfältig." in agent
    assert "Ohne stets: eine Note schlechter." in agent
    assert "| `smtp_send_email` | {\"x\": \"y \\| z\"} | rejected | no | ok |" in agent
    assert "| `load_skill_profile` |" in agent and "| not needed | yes |" in agent
    assert '{"note": 3, "grund": "ohne stets"}' in agent
    # The tool step's own call, the decision's probabilities
    tool = markdown.split("### 1. `teilen`")[1].split("### 2.")[0]
    assert "| `split_text` |" in tool and "Sie arbeitete sorgfältig." in tool
    decision = markdown.split("### 3. `vor`")[1].split("## Result")[0]
    assert "| note | Note 3 (score 3.00) | – | 0.91 |" in decision
    # Honest about what it cannot show
    assert "## Not in this record" in markdown and "system prompt" in markdown


def test_a_review_shows_what_the_person_saw_and_answered(tmp_path):
    started = datetime(2026, 10, 28, 9, 0, tzinfo=timezone.utc)
    run = FlowRunState(execution_id="r1234567890", flow_id="f", session_id="s", status=FlowRunStatus.FAILED,
                       inputs={"zeugnis": "Text"}, error="Step 'x' failed: boom")
    run.steps["durchsicht"] = StepRunState(
        path="durchsicht", step_id="durchsicht", step_type="hitl", status=StepRunStatus.COMPLETED,
        request={"message": "Gesamtnote etwa **2.5**", "show": {"saetze": 2}, "form": []},
        result={"weiter": "Zeugnis anpassen", "zielnote": "2"}, started_at=started, finished_at=started)
    run.steps["x"] = StepRunState(path="x", step_id="x", step_type="script", status=StepRunStatus.FAILED,
                                  error="boom", attempt=2)
    markdown = run_record.render(run, "Flow", run_record.RecordData())
    review = markdown.split("### 1. `durchsicht`")[1].split("### 2.")[0]
    assert "Gesamtnote etwa **2.5**" in review and '"zielnote": "2"' in review and '"saetze": 2' in review
    assert "**Error:** Step 'x' failed: boom" in markdown and ", attempt 2" in markdown
    assert "- 1 answer(s) of a person" in markdown


def test_text_with_code_fences_stays_inside_its_block():
    block = run_record._block("Antwort:\n```json\n{}\n```")
    assert block.startswith("````text\n") and block.endswith("\n````")


def test_no_speed_without_durations():
    """A cloud model reports tokens but no durations: no speed to show."""
    assert run_record._speed([{"prompt_tokens": 900, "eval_tokens": 40}], 900, 40) == ""


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="the time zone is set with time.tzset (not on Windows)")
def test_times_without_a_zone_are_utc(monkeypatch):
    """SQLite returns the tool call log's times without their zone: they
    were an hour early next to the steps' times (CET)."""
    from datetime import datetime, timezone

    monkeypatch.setenv("TZ", "Europe/Berlin")
    time.tzset()
    try:
        aware = datetime(2026, 11, 2, 17, 3, 29, tzinfo=timezone.utc)
        assert run_record._local(aware) == "2026-11-02 18:03:29"
        assert run_record._local(aware.replace(tzinfo=None)) == "2026-11-02 18:03:29"
    finally:
        monkeypatch.undo()
        time.tzset()


def test_a_kept_system_prompt_is_shown_once(tmp_path):
    from visual_agent_forge.backend.services import job_service
    from visual_agent_forge.backend.services.flows import run_record

    turns = [run_record.AgentTurn(job_id=f"job-{i}", session_id="s", at=datetime.now(timezone.utc),
                                  prompt="x", answer="y", status="completed",
                                  telemetry={"system_prompt": "You rate sentences."}) for i in (1, 2)]
    shown = {}
    first = "\n".join(run_record._agent_section(turns[0], [], shown))
    second = "\n".join(run_record._agent_section(turns[1], [], shown))
    assert "System prompt (as sent):" in first and "You rate sentences." in first
    assert "System prompt: the same as at `job-1`." in second and "You rate sentences." not in second
    # Off by default, on with the project setting
    project = make_project(tmp_path)
    assert not job_service.record_system_prompts(project)
    (tmp_path / ".env").write_text("RECORD_SYSTEM_PROMPTS=true\n", encoding="utf-8")
    assert job_service.record_system_prompts(make_project(tmp_path))


def test_a_turns_notice_is_in_the_record():
    """A cut answer (context full, text a parser dropped) was only said in
    the chat: the record showed the answer as if it were complete."""
    turn = run_record.AgentTurn(job_id="job-1", session_id="s", at=datetime.now(timezone.utc),
                                prompt="x", answer="The model responds with a `", status="completed",
                                notices=["The model wrote 5,056 tokens, but only about 1,800 arrived as text"])
    section = "\n".join(run_record._agent_section(turn, []))
    assert "- **Notice:** The model wrote 5,056 tokens" in section
