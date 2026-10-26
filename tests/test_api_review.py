"""API review: file paths stay inside their folder, flow runs and tool
approvals belong to one project, every endpoint needs a key, and the
clients read error details the same way."""

import asyncio

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from flow_helpers import make_project
from visual_agent_forge.backend.api.v1.endpoints import files as files_endpoint
from visual_agent_forge.backend.api.v1.endpoints import flows as flows_endpoint
from visual_agent_forge.backend.api.v1.endpoints import jobs as jobs_endpoint
from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.core.project_loader import get_current_project
from visual_agent_forge.backend.models import AgentJob
from visual_agent_forge.backend.services.approval_service import approval_registry
from visual_agent_forge.backend.services.flows.flow_run_manager import FlowRunConflict, _ActiveRun, flow_run_manager
from visual_agent_forge.frontend.api_clients.backend_api_client.errors import error_detail, error_text
from visual_agent_forge.schemas.flow_runs import FlowRunState


@pytest.fixture
def projects(tmp_path):
    a, b = make_project(tmp_path / "a"), make_project(tmp_path / "b")
    b.id = "p2"
    for project in (a, b):
        project.ensure_directories()
    return {"key-a": a, "key-b": b}


def client_for(projects, *routers):
    app = FastAPI()
    for router, prefix in routers:
        app.include_router(router, prefix=prefix)

    def current(x_api_key: str = __import__("fastapi").Header(alias="X-API-Key")):
        return projects[x_api_key]

    app.dependency_overrides[get_current_project] = current
    return TestClient(app)


def test_files_stay_inside_their_folder(projects):
    project = projects["key-a"]
    (project.path / ".env").write_text("SECRET=1")
    client = client_for(projects, (files_endpoint.router, "/files"))
    headers = {"X-API-Key": "key-a"}
    # Inside the project but outside agents/ or the workbench: refused
    assert client.get("/files/agents/..%2F.env", headers=headers).status_code == 400
    assert client.put("/files/workbench/..%2F..%2F.env", content="SECRET=2", headers=headers,
                      params={"session_id": "s1"}).status_code == 400
    assert (project.path / ".env").read_text() == "SECRET=1"
    # A sub-agent's files are its caller's session folder, as for its tools
    saved = client.put("/files/workbench/notes.txt", content="hi", headers=headers,
                       params={"session_id": "s1/sub_0123abcd"})
    assert saved.status_code == 200 and saved.json()["relative_path"] == "workbench/s1/notes.txt"
    assert client.put("/files/agents/writer.md", content="---\nname: w\n---\n", headers=headers).status_code == 200


def test_every_endpoint_needs_a_key():
    # Only creating a project works without one (the UI has no key yet then),
    # with the list of example packs for it (template data, nothing of a
    # project), and calling a webhook trigger: its URL's token is the secret (a sender
    # cannot have the project's key); tests/test_trigger_webhook.py checks it
    import importlib
    import pkgutil

    from fastapi.routing import APIRoute

    from visual_agent_forge.backend.api.v1 import endpoints

    def calls(dependant):
        for dep in dependant.dependencies:
            yield dep.call
            yield from calls(dep)

    open_routes = []
    for info in pkgutil.iter_modules(endpoints.__path__):
        router = importlib.import_module(f"{endpoints.__name__}.{info.name}").router
        open_routes += [
            f"{sorted(route.methods)[0]} {info.name}{route.path}"
            for route in router.routes
            if isinstance(route, APIRoute) and get_current_project not in set(calls(route.dependant))
        ]
    assert open_routes == ["GET hooks/{token}", "GET projects/examples", "POST projects/"]


def test_flow_runs_belong_to_their_project(projects):
    a, b = projects["key-a"], projects["key-b"]
    run = FlowRunState(execution_id="run-x", flow_id="f", session_id="s")
    flow_run_manager._active["run-x"] = _ActiveRun(run=run, project=a)
    try:
        assert flow_run_manager.request_pause(a, "run-x") is run
        with pytest.raises(FlowRunConflict):
            flow_run_manager.request_pause(b, "run-x")
        client = client_for(projects, (flows_endpoint.router, "/flows"))
        assert client.get("/flows/executions/run-x", headers={"X-API-Key": "key-b"}).status_code == 404
        assert client.post("/flows/executions/run-x/pause", headers={"X-API-Key": "key-b"}).status_code == 409
        assert client.post("/flows/executions/run-x/pause").status_code == 422  # no key at all
    finally:
        flow_run_manager._active.pop("run-x", None)


def test_approvals_belong_to_their_project(projects):
    a = projects["key-a"]
    with get_session_by_path(a.db_path) as db:
        db.add(AgentJob(id="job-a", session_id="s", agent_id="x", status="started"))
        db.commit()
    pending = approval_registry.register("job-a", "smtp_send_email", {"to": "x"})
    try:
        client = client_for(projects, (jobs_endpoint.router, "/jobs"))
        assert [p["job_id"] for p in client.get("/jobs/approvals", headers={"X-API-Key": "key-a"}).json()] == ["job-a"]
        assert client.get("/jobs/approvals", headers={"X-API-Key": "key-b"}).json() == []
        url = f"/jobs/job-a/approvals/{pending.approval_id}"
        assert client.post(url, json={"approved": True}, headers={"X-API-Key": "key-b"}).status_code == 404
        assert client.post(url, json={"approved": True}, headers={"X-API-Key": "key-a"}).json() == {
            "approval_id": pending.approval_id, "status": "approved",
        }
    finally:
        approval_registry.remove(pending.approval_id)


@pytest.mark.parametrize("body, text", [
    ({"detail": "Not found"}, "Not found"),
    ({"detail": [{"msg": "field required"}, {"msg": "too long"}]}, "field required; too long"),
    ({"detail": {"message": "The flow has mapping errors.", "problems": []}}, "The flow has mapping errors."),
])
def test_error_text(body, text):
    assert error_text(httpx.Response(400, json=body)) == text


def test_error_detail_keeps_structure_and_plain_text():
    assert error_detail(httpx.Response(422, json={"detail": {"problems": [1]}})) == {"problems": [1]}
    assert error_text(httpx.Response(502, text="Bad gateway")) == "Bad gateway"
