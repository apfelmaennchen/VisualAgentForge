"""Deleting a session: its history, sub-sessions and work folder, not those
of a session whose name merely starts the same; a locked file (Windows: open
in another program) keeps only itself; never while a job runs in it."""

import os

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from flow_helpers import make_project
from tool_helpers import run_tool
from visual_agent_forge.backend.api.v1.endpoints import sessions as sessions_endpoint
from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.core.project_loader import get_current_project
from visual_agent_forge.backend.forge.tools.library.memory_tool import memory_retrieve_fact, memory_store_fact
from visual_agent_forge.backend.models import AgentJob
from visual_agent_forge.backend.services import session_history
from visual_agent_forge.backend.services.db_services import clear_session_history, save_turn_history


@pytest.fixture
def project(tmp_path):
    project = make_project(tmp_path)
    project.ensure_directories()
    with get_session_by_path(project.db_path) as db:
        for session in ("s1", "s1/sub_0123abcd", "s1/items_0", "s10", "s1x"):
            save_turn_history(db, session, 1, f"question in {session}", [{"type": "content", "content": "ok"}])
    for folder in ("s1", "s1/items_0", "s10", "s1x"):
        (project.workbench_dir / folder).mkdir(parents=True, exist_ok=True)
        (project.workbench_dir / folder / "a.txt").write_text("a")
        (project.workbench_dir / folder / "b.txt").write_text("b")
    return project


def turns(project, session):
    with get_session_by_path(project.db_path) as db:
        return len(session_history.load_turns(db, session))


def client(project):
    app = FastAPI()
    app.include_router(sessions_endpoint.router, prefix="/sessions")
    app.dependency_overrides[get_current_project] = lambda: project
    return TestClient(app)


def test_a_session_goes_with_its_sub_sessions_and_folder_only(project):
    run_tool(memory_store_fact, project, key="user_name", value="Stefan", is_private=False)
    response = client(project).delete("/sessions/s1/history")
    assert response.status_code == 200 and response.json() == {"kept_files": []}
    for gone in ("s1", "s1/sub_0123abcd", "s1/items_0"):
        assert turns(project, gone) == 0
    assert not (project.workbench_dir / "s1").exists()
    # 's10' and 's1x' only start with the same letters
    for kept in ("s10", "s1x"):
        assert turns(project, kept) == 1 and (project.workbench_dir / kept / "a.txt").exists()
    assert run_tool(memory_retrieve_fact, project, key="user_name") == "Stefan"  # project memory stays


def test_a_locked_file_keeps_only_itself(project, monkeypatch):
    unlink = os.unlink

    def locked(path, *args, **kwargs):  # what Windows does to a file open in another program
        if os.fspath(path).endswith("a.txt"):
            raise PermissionError(13, "The process cannot access the file", path)
        return unlink(path, *args, **kwargs)

    monkeypatch.setattr(os, "unlink", locked)
    response = client(project).delete("/sessions/s1/history")
    assert response.status_code == 200
    assert response.json() == {"kept_files": ["s1/a.txt", "s1/items_0/a.txt"]}
    assert (project.workbench_dir / "s1/a.txt").exists() and not (project.workbench_dir / "s1/b.txt").exists()
    assert turns(project, "s1") == 0  # the history is gone anyway


def test_not_while_a_job_runs_in_it(project):
    with get_session_by_path(project.db_path) as db:
        db.add(AgentJob(id="job-1", session_id="s1/sub_0123abcd", agent_id="x", status="started"))
        db.commit()
    response = client(project).delete("/sessions/s1/history")
    assert response.status_code == 409 and "job-1" in response.json()["detail"]
    assert turns(project, "s1") == 1 and (project.workbench_dir / "s1/a.txt").exists()


def test_the_workbench_itself_is_never_deleted(project):
    with get_session_by_path(project.db_path) as db:
        assert clear_session_history(db, ".", workbench_root=project.workbench_dir) == []
    assert (project.workbench_dir / "s10/a.txt").exists()


def test_a_fresh_test_run_keeps_the_attached_files(project):
    # The Agents and Tasks views clear the history before each run; files
    # attached for that run are already in the work folder
    response = client(project).delete("/sessions/s1/history", params={"keep_files": "true"})
    assert response.status_code == 200
    assert turns(project, "s1") == 0 and turns(project, "s1/sub_0123abcd") == 0
    assert (project.workbench_dir / "s1/a.txt").exists() and (project.workbench_dir / "s1/items_0/b.txt").exists()
