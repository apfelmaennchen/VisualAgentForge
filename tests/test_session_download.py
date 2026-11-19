"""The whole session as JSON: the history endpoint with max_turns=0 gives
every turn (the chat's download button), the default the last ten."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from flow_helpers import make_project
from visual_agent_forge.backend.api.v1.endpoints import sessions as sessions_endpoint
from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.core.project_loader import get_current_project
from visual_agent_forge.backend.services.db_services import save_turn_history
from visual_agent_forge.frontend.components.chat_ui.chat_ui_class import session_download_name


def test_all_turns_with_max_turns_0(tmp_path):
    project = make_project(tmp_path)
    project.ensure_directories()
    with get_session_by_path(project.db_path) as db:
        for n in range(1, 13):
            save_turn_history(db, "trico", n, f"question {n}", [{"type": "content", "content": f"answer {n}"}])
    app = FastAPI()
    app.include_router(sessions_endpoint.router, prefix="/sessions")
    app.dependency_overrides[get_current_project] = lambda: project
    api = TestClient(app)
    recent = api.get("/sessions/trico/history").json()["messages"]
    every = api.get("/sessions/trico/history", params={"max_turns": 0}).json()["messages"]
    assert len(recent) == 20 and len(every) == 24  # a prompt and an answer per turn
    assert every[0]["content"] == "question 1" and every[-1]["content"] == "answer 12"


def test_the_file_name_of_a_sub_session():
    assert session_download_name("trico") == "session_trico.json"
    assert session_download_name("flow-x/summarize_0") == "session_flow-x_summarize_0.json"
