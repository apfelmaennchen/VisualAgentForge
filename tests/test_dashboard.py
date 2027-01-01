"""Dashboard: runs and chat jobs of one project, what waits for a person and
model usage, built from the project database."""

import asyncio
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import FastAPI

from flow_helpers import make_project
from visual_agent_forge.backend.api.v1.endpoints import dashboard as dashboard_endpoint
from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.core.project_loader import get_current_project
from visual_agent_forge.backend.models.chat import SessionTurn
from visual_agent_forge.backend.models.flows import FlowRun
from visual_agent_forge.backend.models.jobs import AgentJob
from visual_agent_forge.backend.models.knowledge import ChunkModel
from visual_agent_forge.backend.services.approval_service import ApprovalRegistry, PendingApproval
from visual_agent_forge.backend.services.dashboard_service import build_dashboard, cleanup, project_stats
from visual_agent_forge.frontend.components import dashboard as view
from visual_agent_forge.schemas.dashboard import (
    ActivityItem,
    CleanupRequest,
    CleanupResponse,
    DashboardResponse,
    OllamaStatus,
    ProjectStats,
    SystemInfo,
    WaitingItem,
)
from visual_agent_forge.schemas.flow_runs import (
    FlowRunState,
    FlowRunStatus,
    StepRunState,
    StepRunStatus,
)
from visual_agent_forge.setup_check import RequiredModel, SetupStatus

NOW = datetime(2026, 9, 23, 12, 0, tzinfo=timezone.utc)


def ago(**kwargs) -> datetime:
    # Stored like the app does: naive UTC in SQLite
    return (NOW - timedelta(**kwargs)).replace(tzinfo=None)


def add_run(db, execution_id, status, created, steps=(), total=2, index=0, error=None, flow="report"):
    state = FlowRunState(
        execution_id=execution_id,
        flow_id=flow,
        session_id=f"flow-{execution_id}",
        status=FlowRunStatus(status),
        steps={s.path: s for s in steps},
        current_index=index,
        error=error,
    )
    db.add(FlowRun(
        id=execution_id, flow_id=flow, session_id=state.session_id, status=status,
        current_index=index, total_steps=total, error=error,
        state_json=state.model_dump_json(), created_at=created, updated_at=created,
    ))


def add_job(db, job_id, session, status, created, agent="vaf_default", error=None):
    db.add(AgentJob(id=job_id, session_id=session, agent_id=agent, status=status,
                    error_message=error, created_at=created, updated_at=created))


def add_turn(db, session, created, agent, model, phases):
    turn = SessionTurn(session_id=session, turn_index=0, created_at=created)
    turn.telemetry = {"agent_id": agent, "model": model, "turn_index": 0, "phases": phases}
    db.add(turn)


def phase(prompt, output, seconds):
    return {"prompt_tokens": prompt, "eval_tokens": output, "wall_duration": seconds}


def fill(project):
    db = get_session_by_path(project.db_path)
    add_run(db, "r-done", "completed", ago(hours=5), index=2,
            steps=[StepRunState(path="draft", step_id="draft", step_type="agent", job_id="j-flow")])
    add_run(db, "r-fail", "failed", ago(hours=3), index=1, error="Step 'send' failed: boom")
    add_run(db, "r-review", "awaiting_input", ago(days=20), index=1, flow="review_flow", steps=[
        # A review inside a condition: the condition waits too, listed once (Bibliography)
        StepRunState(path="checked", step_id="checked", step_type="condition",
                     status=StepRunStatus.AWAITING_INPUT, started_at=NOW - timedelta(hours=1)),
        StepRunState(path="checked.then.check", step_id="check", step_type="hitl", name="Check the draft",
                     status=StepRunStatus.AWAITING_INPUT, started_at=NOW - timedelta(hours=1)),
    ])
    add_run(db, "r-old", "completed", ago(days=30))
    add_job(db, "j-flow", "flow-r-done", "completed", ago(hours=5))  # agent step of r-done
    add_job(db, "j-chat", "session-1", "completed", ago(hours=2))
    add_job(db, "j-sub", "session-1/sub_1234abcd", "completed", ago(hours=2))  # a sub-agent
    add_job(db, "j-live", "session-2", "started", ago(minutes=1), agent="mail_agent")
    add_job(db, "j-err", "session-3", "error", ago(hours=1), error="model not found")
    add_job(db, "j-old", "session-4", "completed", ago(days=10))
    add_turn(db, "session-1", ago(hours=2), "vaf_default", "qwen3.5:9b",
             [phase(1000, 100, 2.0), phase(1200, 50, 1.0)])
    add_turn(db, "flow-r-done", ago(hours=5), "vaf_default", "qwen3.5:9b", [phase(500, 20, 1.0)])
    add_turn(db, "session-2", ago(minutes=1), "mail_agent", "gpt-oss:120b-cloud", [phase(300, 30, 4.0)])
    add_turn(db, "session-4", ago(days=10), "vaf_default", "qwen3.5:9b", [phase(9, 9, 9.0)])
    db.commit()
    db.close()


def test_activity_merges_runs_and_chat_jobs(tmp_path):
    project = make_project(tmp_path)
    fill(project)
    dash = build_dashboard(project.db_path, [], days=7, now=NOW)

    listed = [(a.kind, a.id, a.status) for a in dash.activity]
    assert listed == [
        ("chat_job", "j-live", "running"),
        ("chat_job", "j-err", "failed"),
        ("chat_job", "j-chat", "completed"),
        ("flow_run", "r-fail", "failed"),
        ("flow_run", "r-done", "completed"),
        ("flow_run", "r-review", "awaiting_input"),  # older, but still waiting
    ]
    # Agent steps of runs and sub-agents are not listed on their own; old items drop out
    assert not {"j-flow", "j-sub", "j-old", "r-old"} & {a.id for a in dash.activity}

    by_id = {a.id: a for a in dash.activity}
    assert by_id["r-fail"].progress == "step 2 of 2"
    assert by_id["r-fail"].error == "Step 'send' failed: boom"
    assert by_id["r-done"].progress == "step 2 of 2"
    assert by_id["j-err"].error == "model not found"
    assert by_id["j-live"].finished_at is None and by_id["j-chat"].finished_at is not None
    assert by_id["j-chat"].started_at.tzinfo is not None
    assert dash.counts.model_dump() == {"running": 1, "queued": 0, "waiting": 1, "failed": 2, "completed": 2}


def test_queued_jobs_of_the_project_are_listed(tmp_path):
    """Jobs waiting for a slot are not recorded yet: the slot registry names them."""
    from visual_agent_forge.backend.services.job_slots import QueuedJob

    project = make_project(tmp_path)
    queued = [
        QueuedJob("j-wait", "chat-1", "trico", str(project.db_path), since=NOW),
        QueuedJob("j-sub", "chat-1/items_0", "trico", str(project.db_path), since=NOW),  # part of a run
        QueuedJob("j-other", "chat-9", "trico", str(tmp_path / "other.db"), since=NOW),
    ]
    dash = build_dashboard(project.db_path, [], days=7, now=NOW, queued=queued)
    assert [(a.id, a.status) for a in dash.activity] == [("j-wait", "queued")]
    assert dash.counts.queued == 1 and dash.counts.running == 0
    assert view.duration(dash.activity[0], NOW) == ""


def test_limit_cuts_the_list_but_not_the_counts(tmp_path):
    project = make_project(tmp_path)
    fill(project)
    dash = build_dashboard(project.db_path, [], days=7, limit=2, now=NOW)
    assert [a.id for a in dash.activity] == ["j-live", "j-err"]
    assert dash.counts.failed == 2


def test_waiting_review_steps_and_approvals_of_this_project(tmp_path):
    project = make_project(tmp_path)
    fill(project)
    approvals = [
        PendingApproval(approval_id="a1", job_id="j-live", tool="smtp_send_email",
                        args={"to": "anna@example.com", "subject": "Report"}),
        PendingApproval(approval_id="a2", job_id="elsewhere", tool="imap_delete_email", args={}),
    ]
    dash = build_dashboard(project.db_path, approvals, days=7, now=NOW)

    review, approval = dash.waiting
    assert (review.kind, review.title, review.detail, review.execution_id) == (
        "review", "review_flow", "Check the draft", "r-review")
    assert approval.kind == "approval" and approval.approval_id == "a1"
    assert approval.detail == "smtp_send_email"
    assert approval.arguments == '{"to": "anna@example.com", "subject": "Report"}'
    assert (approval.title, approval.session_id, approval.execution_id) == ("mail_agent", "session-2", None)
    assert dash.counts.waiting == 2  # the other project's approval is not counted


def test_approval_of_a_flow_step_points_to_its_run(tmp_path):
    project = make_project(tmp_path)
    db = get_session_by_path(project.db_path)
    add_run(db, "r1", "running", ago(minutes=3), steps=[
        StepRunState(path="send", step_id="send", step_type="agent", job_id="j1",
                     status=StepRunStatus.RUNNING)])
    add_job(db, "j1", "flow-r1", "started", ago(minutes=3))
    db.commit()
    db.close()
    dash = build_dashboard(project.db_path, [PendingApproval("a1", "j1", "smtp_send_email", {})], now=NOW)
    (item,) = dash.waiting
    assert (item.title, item.execution_id, item.flow_id, item.session_id) == ("report", "r1", "report", "flow-r1")
    assert [a.id for a in dash.activity] == ["r1"]


def test_usage_per_agent_and_model(tmp_path):
    project = make_project(tmp_path)
    fill(project)
    dash = build_dashboard(project.db_path, [], days=7, now=NOW)
    usage = {(u.agent_id, u.model): u for u in dash.usage}
    assert set(usage) == {("vaf_default", "qwen3.5:9b"), ("mail_agent", "gpt-oss:120b-cloud")}
    local = usage[("vaf_default", "qwen3.5:9b")]
    assert (local.turns, local.prompt_tokens, local.output_tokens, local.wall_seconds) == (2, 2700, 170, 4.0)
    assert local.avg_seconds == 2.0
    assert dash.usage[0].agent_id == "vaf_default"  # most turns first


def test_empty_project(tmp_path):
    dash = build_dashboard(make_project(tmp_path).db_path, [], now=NOW)
    assert dash.activity == [] and dash.waiting == [] and dash.usage == []
    assert dash.counts.running == 0


def test_endpoint(tmp_path, monkeypatch):
    project = make_project(tmp_path)
    fill(project)
    registry = ApprovalRegistry()
    registry.register("j-live", "smtp_send_email", {"to": "x@example.com"})
    monkeypatch.setattr(dashboard_endpoint, "approval_registry", registry)
    app = FastAPI()
    app.include_router(dashboard_endpoint.router, prefix="/api/v1/dashboard")
    app.dependency_overrides[get_current_project] = lambda: project

    async def get():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            return await client.get("/api/v1/dashboard", params={"days": 365})

    res = asyncio.run(get())
    assert res.status_code == 200, res.text
    dash = DashboardResponse.model_validate(res.json())
    assert dash.days == 365
    assert "r-review" in {a.id for a in dash.activity}  # waiting runs are listed at any age
    assert [w.kind for w in dash.waiting] == ["review", "approval"]


# --- view logic (no browser) ---------------------------------------------------


def item(**kw):
    base = dict(kind="flow_run", id="r1", title="report", session_id="s", status="completed",
                started_at=NOW - timedelta(minutes=3, seconds=5), finished_at=NOW)
    return ActivityItem(**{**base, **kw})


def test_times_and_numbers():
    assert view.ago(NOW - timedelta(seconds=20), NOW) == "just now"
    assert view.ago(NOW - timedelta(minutes=5), NOW) == "5 min ago"
    assert view.ago(NOW - timedelta(hours=3), NOW) == "3 h ago"
    assert view.ago(NOW - timedelta(days=2), NOW) == "2 d ago"
    assert view.duration(item(), NOW) == "3m 05s"
    assert view.duration(item(finished_at=None, started_at=NOW - timedelta(seconds=42)), NOW) == "42s"
    assert view.duration(item(started_at=NOW - timedelta(hours=2, minutes=7)), NOW) == "2h 07m"
    assert [view.tokens(n) for n in (950, 2700, 45_000, 3_200_000)] == ["950", "2.7k", "45k", "3.2M"]


def test_filter_and_targets():
    items = [item(), item(id="j1", kind="chat_job", title="vaf_default", status="failed")]
    assert [i.id for i in view.filter_activity(items, "failed", "all")] == ["j1"]
    assert [i.id for i in view.filter_activity(items, "all", "flow_run")] == ["r1"]
    assert view.open_target(items[0]) == {"view": "flows", "flow_id": "report", "execution_id": "r1"}
    assert view.open_target(items[1]) == {"view": "workbench", "session_id": "s", "agent_id": "vaf_default"}
    approval = WaitingItem(kind="approval", title="mail_agent", detail="smtp_send_email", session_id="s2")
    assert view.open_target(approval) == {"view": "workbench", "session_id": "s2", "agent_id": "mail_agent"}
    review = WaitingItem(kind="review", title="f", detail="check", session_id="s3",
                         execution_id="r9", flow_id="f")
    assert view.open_target(review) == {"view": "flows", "flow_id": "f", "execution_id": "r9"}


def test_waiting_runs_have_no_duration():
    assert view.duration(item(status="awaiting_input"), NOW) == ""
    assert view.duration(item(status="paused"), NOW) == ""


# --- system information -------------------------------------------------------


def test_project_stats(tmp_path):
    project = make_project(tmp_path)
    fill(project)
    for folder, names in (("agents", ["a.md", "b.md", "notes.txt"]), ("tasks", ["t.md"]),
                          ("flows", ["f.md", "sub/g.md"]), ("knowledge", ["x.pdf", "y/z.md", ".hidden"])):
        for name in names:
            path = tmp_path / folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x")
    (tmp_path / "skills" / "reporting").mkdir(parents=True)
    (tmp_path / "skills" / "reporting" / "SKILL.md").write_text("---\nname: reporting\n---\nWrite.\n")
    (tmp_path / "workbench" / "session-1").mkdir(parents=True)
    (tmp_path / "workbench" / "session-1" / "out.csv").write_bytes(b"x" * 1000)
    db = get_session_by_path(project.db_path)
    db.add_all([ChunkModel(file_path="x.pdf", chunk_index=i, content="c") for i in range(3)]
               + [ChunkModel(file_path="y/z.md", chunk_index=0, content="c")])
    db.add(SessionTurn(session_id="session-1/sub_1", turn_index=0))
    db.commit()
    db.close()

    stats = project_stats(project)
    assert (stats.agents, stats.tasks, stats.flows) == (2, 1, 2)
    assert (stats.skills, stats.builtin_skills) == (1, 6)  # reporting; vaf_help, run_flows and the four authoring skills
    assert (stats.knowledge_files, stats.indexed_files, stats.chunks) == (2, 2, 4)
    # session-1, flow-r-done, session-2, session-4; not the sub-agent's session
    assert stats.sessions == 4
    assert stats.workbench_bytes == 1000 and stats.db_bytes > 0


def test_system_endpoint(tmp_path, monkeypatch):
    project = make_project(tmp_path)

    async def fake_check():
        return SetupStatus(ollama_url="http://localhost:11434", reachable=False, error="refused",
                           models=[RequiredModel("chat", "qwen3.5:9b", True, "agents")])

    monkeypatch.setattr(dashboard_endpoint.setup_check, "check_async", fake_check)
    app = FastAPI()
    app.include_router(dashboard_endpoint.router, prefix="/api/v1/dashboard")
    app.dependency_overrides[get_current_project] = lambda: project

    async def get():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            return await client.get("/api/v1/dashboard/system")

    res = asyncio.run(get())
    assert res.status_code == 200, res.text
    info = SystemInfo.model_validate(res.json())
    assert not info.ollama.reachable and info.ollama.models[0].name == "qwen3.5:9b"
    assert info.project.slug == "test" and info.version


def test_system_lines():
    info = SystemInfo(version="0.1.0", vaf_dir="/v", ollama=OllamaStatus(url="u", reachable=True),
                      project=ProjectStats(name="Demo", slug="demo", path="/p", agents=1, tasks=2,
                                           flows=0, skills=1, builtin_skills=1, knowledge_files=5,
                                           indexed_files=4, chunks=1))
    assert view.definitions_line(info) == "1 agent · 2 tasks · 0 flows · 1 skill (+1 built-in)"
    assert view.knowledge_line(info) == "5 files, 4 indexed · 1 chunk"
    assert view.size(0) == "0 B" and view.size(2048) == "2.0 KB"


# --- cleanup ------------------------------------------------------------------


def remaining(project):
    db = get_session_by_path(project.db_path)
    try:
        return ({r.id for r in db.query(FlowRun).all()}, {j.id for j in db.query(AgentJob).all()},
                db.query(SessionTurn).count())
    finally:
        db.close()


def test_cleanup_keeps_running_waiting_and_history(tmp_path):
    project = make_project(tmp_path)
    fill(project)
    db = get_session_by_path(project.db_path)
    add_run(db, "r-live", "running", ago(days=40))  # e.g. a CLI run of another process
    add_run(db, "r-driven", "failed", ago(days=40))  # stored as failed, but driven right now
    db.commit()
    db.close()

    result = cleanup(project.db_path, CleanupRequest(), active_runs=["r-driven"], now=NOW)
    runs, jobs, turns = remaining(project)
    assert runs == {"r-review", "r-live", "r-driven"}
    assert jobs == {"j-live"}
    assert (result.flow_runs, result.chat_jobs) == (3, 5)
    assert turns == 4  # chat history and usage stay


def test_cleanup_by_age_and_kind(tmp_path):
    project = make_project(tmp_path)
    fill(project)
    result = cleanup(project.db_path, CleanupRequest(older_than_days=7, chat_jobs=False), now=NOW)
    runs, jobs, _ = remaining(project)
    assert result.flow_runs == 1 and "r-old" not in runs and "r-fail" in runs
    assert result.chat_jobs == 0 and "j-old" in jobs


def test_cleanup_waiting_runs_only_when_asked(tmp_path):
    project = make_project(tmp_path)
    fill(project)
    cleanup(project.db_path, CleanupRequest(flow_runs=False, chat_jobs=False, waiting_runs=True), now=NOW)
    runs, _, _ = remaining(project)
    assert "r-review" not in runs and {"r-done", "r-fail", "r-old"} <= runs


def test_cleanup_endpoint(tmp_path, monkeypatch):
    project = make_project(tmp_path)
    fill(project)
    app = FastAPI()
    app.include_router(dashboard_endpoint.router, prefix="/api/v1/dashboard")
    app.dependency_overrides[get_current_project] = lambda: project

    async def post():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            return await client.post("/api/v1/dashboard/cleanup", json={"chat_jobs": False})

    res = asyncio.run(post())
    assert res.status_code == 200, res.text
    assert CleanupResponse.model_validate(res.json()).flow_runs == 3
