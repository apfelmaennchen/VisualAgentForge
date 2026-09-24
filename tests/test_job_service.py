"""Job worker review: the job's status and result in `agent_jobs`, the
jobs API contract, and background runs that do not raise into the server."""

import asyncio

import httpx
import pytest
from fastapi import FastAPI

from test_turn_history import DeletingOrchestrator, make_job, project  # noqa: F401 (fixture)
from visual_agent_forge.backend.api.v1.endpoints import jobs as jobs_endpoint
from visual_agent_forge.backend.core.database import get_db, get_session_by_path
from visual_agent_forge.backend.core.project_loader import get_current_project
from visual_agent_forge.backend.models import AgentJob
from visual_agent_forge.backend.services import job_service
from visual_agent_forge.backend.services.job_service import final_result
from visual_agent_forge.schemas.jobs import JOB_COMPLETED, JOB_ERROR, JobInfo, JobListResponse


def job_row(project, job_id):
    with get_session_by_path(project.db_path) as db:
        row = db.get(AgentJob, job_id)
        return (row.status, row.result, row.error_message) if row else None


def test_final_result_is_the_last_message_parsed():
    assert final_result([{"role": "assistant", "content": '{"a": 1}'}]) == {"a": 1}
    assert final_result([{"role": "assistant", "content": "plain text"}]) == "plain text"
    assert final_result([{"role": "assistant", "content": [1, 2]}]) == [1, 2]
    assert final_result([{"role": "assistant", "content": None}]) is None
    assert final_result("already text") == "already text"
    assert final_result([]) == []


def test_completed_job_is_recorded(project):
    job = make_job(project)
    assert asyncio.run(job_service.run_agent_worker(job)) == "All deleted."
    assert job_row(project, job.job_id) == (JOB_COMPLETED, "All deleted.", None)
    with get_session_by_path(project.db_path) as db:
        assert db.get(AgentJob, job.job_id).pid == __import__("os").getpid()  # see core/processes.py
    assert job.job_id not in job_service.RUNNING_TASKS


def test_failed_job_is_recorded_and_not_raised_into_the_server(project):
    DeletingOrchestrator.fail_after = 1
    job = make_job(project)
    with pytest.raises(RuntimeError):
        asyncio.run(job_service.run_agent_worker(job))
    assert job_row(project, job.job_id)[0::2] == (JOB_ERROR, "model crashed")
    # POST /jobs/run: the error is recorded (status, history, log), not raised again
    second = make_job(project)
    asyncio.run(job_service.run_in_background(second))
    assert job_row(project, second.job_id)[0] == JOB_ERROR


def test_jobs_api_contract(project):
    job = make_job(project)
    asyncio.run(job_service.run_agent_worker(job))
    app = FastAPI()
    app.include_router(jobs_endpoint.router, prefix="/jobs")
    app.dependency_overrides[get_current_project] = lambda: project

    def db():
        with get_session_by_path(project.db_path) as session:
            yield session

    app.dependency_overrides[get_db] = db

    async def calls():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            listed = JobListResponse.model_validate((await client.get("/jobs", params={"session_id": "s1"})).json())
            one = JobInfo.model_validate((await client.get(f"/jobs/{job.job_id}")).json())
            cancel = (await client.post(f"/jobs/{job.job_id}/cancel")).json()
            missing = await client.get("/jobs/job-nope")
            return listed, one, cancel, missing.status_code

    listed, one, cancel, missing = asyncio.run(calls())
    assert listed.total == 1 and listed.jobs[0].id == job.job_id
    assert (one.status, one.result, one.agent_id) == (JOB_COMPLETED, "All deleted.", "cleaner")
    assert one.created_at is not None
    # Cancelling a finished job reports its final status
    assert cancel["job_id"] == job.job_id and cancel["status"] == JOB_COMPLETED
    assert missing == 404


def test_jobs_and_tool_calls_are_logged(project, caplog):
    caplog.set_level("INFO", logger="vaf")
    job = make_job(project)
    asyncio.run(job_service.run_agent_worker(job))
    lines = "\n".join(r.getMessage() for r in caplog.records if r.name == "vaf")
    assert f"Job '{job.job_id}' started: agent cleaner, session s1" in lines
    assert f"Tool delete_mail ({job.job_id}): ok" in lines
    assert f"Job '{job.job_id}' completed in" in lines and "(3 tool calls)" in lines
    # Arguments stay out of the log (they can be private); the tool_calls table has them
    assert "email_id" not in lines
