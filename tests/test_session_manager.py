"""Session manager (Dashboard › Sessions): the overview counts sub-sessions
into their session and lists them under it; archived sessions leave the selectors but stay whole."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from flow_helpers import make_project
from visual_agent_forge.backend.api.v1.endpoints import sessions as sessions_endpoint
from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.core.project_loader import get_current_project
from visual_agent_forge.backend.models import AgentJob
from visual_agent_forge.backend.services.db_services import save_turn_history


@pytest.fixture
def project(tmp_path):
    project = make_project(tmp_path)
    project.ensure_directories()
    with get_session_by_path(project.db_path) as db:
        for session, prompt in (("rufus", "Hi, I am Stefan"), ("rufus", "Weather?"), ("rufus/sub_0123abcd", "Summarize"),
                                ("flow-review-1a2b3c4d", "Research heat pumps"), ("agent-default_agent", "test")):
            save_turn_history(db, session, 1, prompt, [{"type": "content", "content": "ok"}])
        db.add(AgentJob(id="job-1", session_id="rufus/sub_0123abcd", agent_id="x", status="started"))
        db.commit()
    (project.workbench_dir / "rufus").mkdir(parents=True)
    (project.workbench_dir / "rufus" / "notes.txt").write_text("12345")
    (project.workbench_dir / "only-files").mkdir()
    (project.workbench_dir / "only-files" / "a.pdf").write_bytes(b"x" * 10)
    return project


def client(project):
    app = FastAPI()
    app.include_router(sessions_endpoint.router, prefix="/sessions")
    app.dependency_overrides[get_current_project] = lambda: project
    return TestClient(app)


def test_overview(project):
    sessions = {s["session_id"]: s for s in client(project).get("/sessions/overview").json()["sessions"]}
    assert set(sessions) == {"rufus", "flow-review-1a2b3c4d", "agent-default_agent", "only-files"}
    rufus = sessions["rufus"]
    assert (rufus["kind"], rufus["turns"], rufus["sub_sessions"], rufus["files"], rufus["bytes"]) == ("chat", 3, 1, 1, 5)
    assert rufus["first_prompt"] == "Hi, I am Stefan" and rufus["running"]  # a sub-agent runs in it
    # Listed under its session for audit: which agent, what it was asked
    assert [(s["session_id"], s["agent_id"], s["turns"], s["first_prompt"]) for s in rufus["subs"]] == [
        ("rufus/sub_0123abcd", "x", 1, "Summarize")]
    assert sessions["flow-review-1a2b3c4d"]["subs"] == []
    assert sessions["flow-review-1a2b3c4d"]["kind"] == "flow" and sessions["agent-default_agent"]["kind"] == "test"
    assert sessions["only-files"]["turns"] == 0 and sessions["only-files"]["last_at"]  # files only: still listed


def test_archived_sessions_leave_the_selectors_and_come_back(project):
    api = client(project)
    assert api.get("/sessions").json()["sessions"] == ["agent-default_agent", "flow-review-1a2b3c4d", "rufus"]
    assert api.put("/sessions/rufus/archive").status_code == 204
    assert "rufus" not in api.get("/sessions").json()["sessions"]  # sub-sessions were never listed
    overview = {s["session_id"]: s for s in api.get("/sessions/overview").json()["sessions"]}
    assert overview["rufus"]["archived"] and overview["rufus"]["turns"] == 3  # kept whole
    assert api.delete("/sessions/rufus/archive").status_code == 204
    assert "rufus" in api.get("/sessions").json()["sessions"]


def test_deleting_an_archived_session_removes_it_everywhere(project):
    api = client(project)
    api.put("/sessions/flow-review-1a2b3c4d/archive")
    assert api.delete("/sessions/flow-review-1a2b3c4d/history").status_code == 200
    overview = {s["session_id"] for s in api.get("/sessions/overview").json()["sessions"]}
    assert "flow-review-1a2b3c4d" not in overview


def test_filters():
    from datetime import datetime, timedelta, timezone

    from visual_agent_forge.frontend.components.session_manager import matches
    from visual_agent_forge.schemas.sessions import SessionSummary

    now = datetime(2026, 9, 28, tzinfo=timezone.utc)
    old = SessionSummary(session_id="session-1a2b", first_prompt="Offer for Miller", last_at=now - timedelta(days=40))
    new = SessionSummary(session_id="task-summarize_task", kind="test", last_at=now - timedelta(hours=2), archived=True)
    assert matches(old, "miller offer", "all", 0, False, now) and not matches(old, "invoice", "all", 0, False, now)
    assert matches(old, "", "all", 30, False, now) and not matches(new, "", "all", 30, True, now)  # unused for 30 days
    assert not matches(new, "", "all", 0, False, now) and matches(new, "", "test", 0, True, now)  # archived: only when shown
    assert not matches(old, "", "test", 0, False, now)


def test_a_search_for_a_sub_agent_finds_the_sessions_that_used_it(project):
    from visual_agent_forge.frontend.components.session_manager import matches
    from visual_agent_forge.schemas.sessions import SessionSummary

    sessions = [SessionSummary.model_validate(s) for s in client(project).get("/sessions/overview").json()["sessions"]]
    found = [s.session_id for s in sessions if matches(s, "summarize", "all", 0, False)]
    assert found == ["rufus"]
