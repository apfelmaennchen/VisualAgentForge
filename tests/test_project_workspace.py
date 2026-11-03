"""Projects in the UI: key file, per-project clients, create/connect (frontend/project_workspace.py)."""

import asyncio
import stat
import sys

import pytest
from pydantic import ValidationError

from visual_agent_forge.schemas.projects import CreateProjectRequest, CreateProjectResponse, ProjectInfo
from visual_agent_forge.frontend.project_workspace import (
    ProjectKey,
    ProjectKeyring,
    ProjectWorkspace,
    project_slug,
)

VALID = {"vaf_live_a": ("proj_a_1", "Alpha", "alpha"), "vaf_live_b": ("proj_b_2", "Beta", "beta")}


class FakeProjects:
    def __init__(self, key, log):
        self.key, self.log = key, log

    async def resolve(self):
        if self.key not in VALID:
            return None, "Failed to resolve project (401): invalid key"
        pid, name, slug = VALID[self.key]
        folders = {f: f"/p/{slug}/{f}" for f in ProjectInfo.model_fields if f not in ("id", "name", "slug")}
        return ProjectInfo(id=pid, name=name, slug=slug, **folders), None

    async def create(self, name, slug, examples=None):
        self.log.append(("create", name, slug, self.key))
        if slug == "taken":
            return None, "Could not create the project (400): exists"
        return CreateProjectResponse(project_id=f"proj_{slug}_x", name=name, slug=slug, path=f"/p/{slug}",
                                     api_key=f"vaf_live_{slug}", message="keep it"), None


class FakeClient:
    def __init__(self, key, log):
        self.api_key = key
        self.projects = FakeProjects(key, log)
        self.closed = False

    async def close(self):
        self.closed = True


def make_workspace(tmp_path, monkeypatch):
    from visual_agent_forge.frontend import project_workspace

    monkeypatch.setattr(project_workspace.settings, "API_KEY", None)
    log = []
    ws = ProjectWorkspace(ProjectKeyring(tmp_path / "project_keys.json"), lambda key: FakeClient(key, log))
    return ws, log


def run(coro):
    return asyncio.run(coro)


def test_slug():
    assert project_slug(" Client Miller GmbH ") == "client_miller_gmbh"
    assert project_slug("../../etc") == "etc"
    assert project_slug("!!!") == ""


def test_backend_rejects_unsafe_slugs():
    CreateProjectRequest(name="x", slug="client-miller_2")
    for bad in ("../x", "a/b", "", "Upper", ".hidden", "a" * 65):
        with pytest.raises(ValidationError):
            CreateProjectRequest(name="x", slug=bad)


def test_keyring_file_is_private_and_keeps_active(tmp_path):
    ring = ProjectKeyring(tmp_path / "keys.json")
    assert ring.projects() == [] and ring.active_id() is None
    ring.add(ProjectKey(id="p2", name="beta", slug="b", api_key="k2"))
    ring.add(ProjectKey(id="p1", name="Alpha", slug="a", api_key="k1"), activate=False)
    assert [p.id for p in ring.projects()] == ["p1", "p2"]  # sorted by name
    assert ring.active_id() == "p2"
    ring.set_active("p1")
    assert ProjectKeyring(tmp_path / "keys.json").active_id() == "p1"
    if sys.platform != "win32":  # Windows has no owner-only mode bits (the user folder is private)
        assert stat.S_IMODE((tmp_path / "keys.json").stat().st_mode) == 0o600
    with pytest.raises(KeyError):
        ring.set_active("nope")


def test_create_stores_key_and_activates(tmp_path, monkeypatch):
    ws, log = make_workspace(tmp_path, monkeypatch)
    entry, err = run(ws.create("  Client Miller "))
    assert err is None and entry.slug == "client_miller"
    assert log == [("create", "Client Miller", "client_miller", "")]  # no key needed to create
    assert ws.keyring.active_id() == entry.id
    assert ws.keyring.get(entry.id).api_key == "vaf_live_client_miller"

    assert run(ws.create("taken")) == (None, "Could not create the project (400): exists")
    assert run(ws.create("???"))[1].startswith("Please enter a name")


def test_connect_checks_the_key(tmp_path, monkeypatch):
    ws, _ = make_workspace(tmp_path, monkeypatch)
    assert run(ws.connect("vaf_live_wrong")) == (None, "The backend does not know this key.")
    entry, err = run(ws.connect(" vaf_live_b "))
    assert err is None and (entry.id, entry.api_key) == ("proj_b_2", "vaf_live_b")


def test_one_client_and_store_per_project(tmp_path, monkeypatch):
    ws, _ = make_workspace(tmp_path, monkeypatch)
    run(ws.connect("vaf_live_a"))
    run(ws.connect("vaf_live_b"))
    a, b = ws.bundle("proj_a_1"), ws.bundle("proj_b_2")
    assert a.api_client.api_key == "vaf_live_a" and b.api_client.api_key == "vaf_live_b"
    assert a.job_store is not b.job_store and a.flow_run_store is not b.flow_run_store
    assert ws.bundle("proj_a_1") is a  # cached
    assert run(ws.active()).project.id == "proj_b_2"  # last connected is active
    ws.set_active("proj_a_1")
    assert run(ws.active()) is a
    assert ws.bundle("unknown") is None


def test_first_start_imports_key_from_environment(tmp_path, monkeypatch):
    from visual_agent_forge.frontend import project_workspace

    ws, _ = make_workspace(tmp_path, monkeypatch)
    monkeypatch.setattr(project_workspace.settings, "API_KEY", "vaf_live_a")
    assert run(ws.active()).project.id == "proj_a_1"


def test_first_start_without_keys_has_no_project(tmp_path, monkeypatch):
    ws, _ = make_workspace(tmp_path, monkeypatch)
    assert run(ws.active()) is None


def test_resolve_response_never_contains_env_values(tmp_path):
    from flow_helpers import make_project

    from visual_agent_forge.backend.core.project_loader import project_info

    project = make_project(tmp_path)
    project.env_vars["SMTP_PASSWORD"] = "secret"
    body = project_info(project).model_dump_json()
    assert "secret" not in body and "env_vars" not in body and project.slug in body


def test_projects_cannot_be_listed_without_a_key():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from visual_agent_forge.backend.api.v1.router import api_router

    app = FastAPI()
    app.include_router(api_router, prefix="/api/v1")
    response = TestClient(app).get("/api/v1/projects/")
    assert response.status_code == 405  # only POST (create) remains
