"""Project management review: creating a project, the projects.json
registry (atomic, never reset when unreadable) and API key resolution."""

import json
import subprocess

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from visual_agent_forge.backend.api.v1.endpoints import projects as projects_endpoint
from visual_agent_forge.backend.core import project_loader
from visual_agent_forge.backend.core.vaf_exceptions import InvalidAPIKeyError, ProjectConfigError
from visual_agent_forge.backend.schemas.project import CreateProjectRequest
from visual_agent_forge.config import settings


@pytest.fixture(autouse=True)
def vaf_home(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DIR", tmp_path)
    project_loader.invalidate_key_cache()
    yield tmp_path
    project_loader.invalidate_key_cache()


def create(slug="kunde", name="Kunde"):
    return project_loader.create_new_project(CreateProjectRequest(name=name, slug=slug))


def test_new_project_from_the_template(vaf_home):
    created = create()
    folder = vaf_home / "projects" / "kunde"
    assert created.path == str(folder)
    assert (folder / "agents" / "default_agent.md").is_file() and (folder / ".gitignore").is_file()
    assert (folder / ".env").read_text().startswith("# Settings and secrets of the project 'Kunde'")
    assert (folder / "knowledge").is_dir() and (folder / ".forge" / "workbench").is_dir()
    registry = json.loads(settings.PROJECTS_JSON.read_text())["projects"]
    assert list(registry) == [created.project_id]
    assert created.api_key not in settings.PROJECTS_JSON.read_text()  # only its hash
    assert not list(vaf_home.glob(".projects-*"))  # no temp file left
    # The key opens the project; the second lookup comes from the cache
    project = project_loader.resolve_project_from_key(created.api_key)
    assert (project.slug, project.name) == ("kunde", "Kunde")
    assert project_loader.resolve_project_from_key(created.api_key) is project
    with pytest.raises(InvalidAPIKeyError):
        project_loader.resolve_project_from_key("vaf_live_wrong")


def test_a_second_project_keeps_the_first(vaf_home):
    first, second = create("a", "A"), create("b", "B")
    assert [r.slug for r in project_loader.registered_projects()] == ["a", "b"]
    assert project_loader.resolve_project_from_key(first.api_key).slug == "a"
    assert project_loader.resolve_project_from_key(second.api_key).slug == "b"
    with pytest.raises(ValueError, match="already exists"):
        create("a", "Again")


def test_unreadable_registry_is_never_reset(vaf_home):
    create("a", "A")
    settings.PROJECTS_JSON.write_text('{"projects": {"broken', encoding="utf-8")
    before = settings.PROJECTS_JSON.read_text()
    # Before: creating a project reset the file and dropped every project in it
    with pytest.raises(ProjectConfigError, match="Cannot read"):
        create("b", "B")
    assert settings.PROJECTS_JSON.read_text() == before
    assert not (vaf_home / "projects" / "b").exists()
    with pytest.raises(ProjectConfigError):
        project_loader.resolve_project_from_key("any")


def test_failed_creation_leaves_nothing_behind(vaf_home, monkeypatch):
    def fail(records):
        raise OSError("disk full")

    monkeypatch.setattr(project_loader, "_save_registry", fail)
    with pytest.raises(OSError):
        create()
    # The same name can be tried again
    assert not (vaf_home / "projects" / "kunde").exists()
    monkeypatch.undo()
    monkeypatch.setattr(settings, "DIR", vaf_home)
    assert create().slug == "kunde"


def test_fields_of_other_versions_survive(vaf_home):
    settings.PROJECTS_JSON.write_text(json.dumps({"projects": {"p0": {
        "id": "p0", "name": "Old", "slug": "old", "path": "/x", "api_key_hash": "h", "color": "red",
    }}}))
    create()
    assert json.loads(settings.PROJECTS_JSON.read_text())["projects"]["p0"]["color"] == "red"


def test_project_without_git_still_works(vaf_home, monkeypatch):
    def no_git(*args, **kwargs):
        raise FileNotFoundError("git")

    monkeypatch.setattr(subprocess, "run", no_git)
    assert create().slug == "kunde"


def test_projects_api(vaf_home):
    app = FastAPI()
    app.include_router(projects_endpoint.router, prefix="/projects")
    client = TestClient(app)
    created = client.post("/projects/", json={"name": "Kunde", "slug": "kunde"})
    assert created.status_code == 201
    key = created.json()["api_key"]
    resolved = client.get("/projects/resolve", headers={"X-API-Key": key}).json()
    assert resolved["slug"] == "kunde" and "env_vars" not in resolved
    assert client.post("/projects/", json={"name": "Kunde", "slug": "kunde"}).status_code == 400
    assert client.post("/projects/", json={"name": "X", "slug": "../evil"}).status_code == 422


def test_cli_reports_an_unreadable_registry(vaf_home):
    from visual_agent_forge import cli

    settings.PROJECTS_JSON.write_text("not json")
    with pytest.raises(cli.CliError, match="Cannot read"):
        cli.resolve_project(None)
