"""After a stop, the server cleans up a project's database when it first
opens it (not all projects at startup), and never touches what another
process still runs, e.g. a `vaf` CLI run from cron."""

import asyncio
import os

import pytest

from flow_helpers import make_project
from visual_agent_forge.backend.core import database
from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.models import AgentJob, SessionMessage
from visual_agent_forge.backend.models.flows import FlowRun
from visual_agent_forge.backend.services.db_services import save_user_prompt_turn, start_assistant_message
from visual_agent_forge.schemas.flow_runs import FlowRunState, FlowRunStatus

DEAD_PID = 2**22 + 12345  # above the usual pid range: no such process
LIVE_PID = os.getppid()  # the test runner's parent: alive, and not this process


def seed(project):
    """A stopped server's leftovers and a CLI run that is still going."""
    with get_session_by_path(project.db_path) as db:
        for job_id, pid in (("job-dead", DEAD_PID), ("job-cli", LIVE_PID), ("job-old", None)):
            db.add(AgentJob(id=job_id, session_id=f"s-{job_id}", agent_id="a", status="started", pid=pid))
            turn = save_user_prompt_turn(db=db, session_id=f"s-{job_id}", turn_index=0, prompt="hi")
            start_assistant_message(db, turn, telemetry={"job_id": job_id})
        for run_id, pid in (("run-dead", DEAD_PID), ("run-cli", LIVE_PID)):
            state = FlowRunState(execution_id=run_id, flow_id="f", session_id="s", status=FlowRunStatus.RUNNING)
            db.add(FlowRun(id=run_id, flow_id="f", session_id="s", status="running", state_json=state.model_dump_json(), pid=pid))
        db.commit()


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "_clean_up_on_open", False)
    project = make_project(tmp_path)
    seed(project)
    database.close_all_engines()  # the next open is the "first" one of a new server
    return project


def statuses(project):
    with get_session_by_path(project.db_path) as db:
        jobs = {j.id: j.status for j in db.query(AgentJob).all()}
        turns = {m.turn.telemetry["job_id"]: m.status for m in db.query(SessionMessage).all()}
        runs = {r.id: r.status for r in db.query(FlowRun).all()}
    return jobs, turns, runs


def test_the_first_open_cleans_up_but_spares_other_processes(project, monkeypatch):
    monkeypatch.setattr(database, "_clean_up_on_open", True)
    jobs, turns, runs = statuses(project)
    assert jobs == {"job-dead": "cancelled", "job-old": "cancelled", "job-cli": "started"}
    assert turns == {"job-dead": "interrupted", "job-old": "interrupted", "job-cli": "running"}
    assert runs == {"run-dead": "failed", "run-cli": "running"}


def test_the_cli_never_cleans_up(project):
    # _clean_up_on_open stays off outside the server
    jobs, turns, runs = statuses(project)
    assert set(jobs.values()) == {"started"} and set(runs.values()) == {"running"}


def test_a_run_of_another_process_is_shown_as_running(project):
    from visual_agent_forge.backend.services.flows.flow_run_manager import FlowRunManager

    manager = FlowRunManager()
    assert asyncio.run(manager.get(project, "run-cli")).status is FlowRunStatus.RUNNING
    # The one whose process is gone becomes failed and resumable
    assert asyncio.run(manager.get(project, "run-dead")).status is FlowRunStatus.FAILED


def test_jobs_and_runs_record_their_process(project):
    from visual_agent_forge.backend.services.flows import flow_run_repository as repo

    state = FlowRunState(execution_id="run-new", flow_id="f", session_id="s")
    repo.save_run(project.db_path, state, state.model_dump_json())
    assert repo.run_pid(project.db_path, "run-new") == os.getpid()
