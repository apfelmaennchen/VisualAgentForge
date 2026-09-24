"""VAF logs its own events (one line each, no content): refused tool
accesses as warnings, changed definitions, knowledge files, deleted
sessions, Ollama coming and going. Content stays in the database."""

import pytest

from flow_helpers import make_project
from visual_agent_forge import setup_check
from visual_agent_forge.backend.forge.tools import ToolExecutor, ollama_tool


def vaf_lines(caplog):
    return [(r.levelname, r.getMessage()) for r in caplog.records if r.name == "vaf"]


@ollama_tool()
def read_secret(path: str) -> str:
    """Reads a file (test tool that is refused)."""
    raise PermissionError(f"Access denied: '{path}' lies outside the session folder.")


def test_a_refused_access_is_a_warning(caplog):
    caplog.set_level("INFO", logger="vaf")
    result = ToolExecutor([read_secret], context={"_job_id": "job-1"}).execute("read_secret", {"path": "../.env"})
    assert result.is_error
    assert ("WARNING", "Tool read_secret (job-1): blocked: Execution error in tool 'read_secret': "
            "Access denied: '../.env' lies outside the session folder.") in vaf_lines(caplog)


def test_definition_changes_are_logged_without_content(tmp_path, caplog):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from visual_agent_forge.backend.api.v1.endpoints import files as files_endpoint
    from visual_agent_forge.backend.core.project_loader import get_current_project

    project = make_project(tmp_path)
    project.ensure_directories()
    app = FastAPI()
    app.include_router(files_endpoint.router, prefix="/files")
    app.dependency_overrides[get_current_project] = lambda: project
    client = TestClient(app)
    caplog.set_level("INFO", logger="vaf")
    client.put("/files/agents/writer.md", content="---\nname: writer\n---\nSecret prompt.")
    client.put("/files/agents/writer.md", content="---\nname: writer\n---\nNew prompt.")
    client.delete("/files/agents/writer.md")
    client.put("/files/workbench/notes.txt", content="private", params={"session_id": "s1"})
    lines = [message for _, message in vaf_lines(caplog)]
    assert lines == ["agents/writer.md created (test).", "agents/writer.md saved (test).",
                     "agents/writer.md deleted (test)."]  # work files of sessions are content


def test_knowledge_files_and_sessions(tmp_path, caplog):
    from visual_agent_forge.backend.core.database import get_session_by_path
    from visual_agent_forge.backend.services.db_services import clear_session_history, save_user_prompt_turn
    from visual_agent_forge.backend.services.knowledge import knowledge_status

    project = make_project(tmp_path)
    project.ensure_directories()
    caplog.set_level("INFO", logger="vaf")
    knowledge_status.save_uploads(project, "", [("terms.md", b"# Terms")])
    knowledge_status.create_folder(project, "contracts")
    with get_session_by_path(project.db_path) as db:
        save_user_prompt_turn(db=db, session_id="s1", turn_index=0, prompt="hello")
        clear_session_history(db, "s1")
    lines = [message for _, message in vaf_lines(caplog)]
    assert "Knowledge: uploaded terms.md (test)." in lines
    assert "Knowledge: created folder contracts (test)." in lines
    assert "Session 's1' deleted (1 turns, 0 sub-sessions)." in lines


def test_ollama_is_logged_when_it_comes_and_goes(monkeypatch, caplog):
    import httpx

    monkeypatch.setattr(setup_check, "_last_reachable", None)
    caplog.set_level("INFO", logger="vaf")
    up = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"models": []})))
    down = httpx.Client(transport=httpx.MockTransport(lambda r: (_ for _ in ()).throw(httpx.ConnectError("refused"))))
    for client in (up, up, down, down, up):
        setup_check.check(client)
    levels = [(level, message.split(" at ")[0]) for level, message in vaf_lines(caplog)]
    assert levels == [("INFO", "Ollama reachable"), ("WARNING", "Ollama does not answer"),
                      ("INFO", "Ollama reachable")]  # one line per change, not per check


def test_refused_api_keys_are_always_logged(tmp_path, monkeypatch, caplog):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from visual_agent_forge.backend.api.errors import install_error_handlers
    from visual_agent_forge.backend.api.v1.router import api_router
    from visual_agent_forge.backend.core import project_loader
    from visual_agent_forge.config import settings

    monkeypatch.setattr(settings, "DIR", tmp_path)
    project_loader.invalidate_key_cache()
    (tmp_path / "projects.json").write_text('{"projects": {}}')
    app = FastAPI()
    app.include_router(api_router, prefix="/api/v1")
    install_error_handlers(app)
    client = TestClient(app)
    caplog.set_level("INFO", logger="vaf")
    wrong = client.get("/api/v1/agents", headers={"X-API-Key": "vaf_live_guessed"})
    missing = client.get("/api/v1/agents")  # no header: 401 too, not FastAPI's 422
    assert (wrong.status_code, missing.status_code) == (401, 401)
    warnings = [m for level, m in vaf_lines(caplog) if level == "WARNING"]
    assert warnings[0].startswith("Refused API request GET /api/v1/agents from testclient: Provided X-API-Key")
    assert "missing or empty" in warnings[1]
    assert not any("vaf_live_guessed" in m for m in warnings)  # never the key itself
