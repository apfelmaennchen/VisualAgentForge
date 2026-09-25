"""GET /files/{file_type}: listing definition files for editor selectors."""

import asyncio

import httpx
from fastapi import FastAPI

from flow_helpers import make_project
from visual_agent_forge.backend.api.v1.endpoints import files as files_endpoint
from visual_agent_forge.backend.core.project_loader import get_current_project
from visual_agent_forge.frontend.api_clients.backend_api_client.files_client import FilesClient


def test_list_files(tmp_path):
    project = make_project(tmp_path)
    (tmp_path / "tasks" / "sub").mkdir(parents=True)
    (tmp_path / "tasks" / "b.md").write_text("x")
    (tmp_path / "tasks" / "sub" / "a.md").write_text("x")
    (tmp_path / "tasks" / "notes.txt").write_text("x")

    app = FastAPI()
    app.include_router(files_endpoint.router, prefix="/api/v1/files")
    app.dependency_overrides[get_current_project] = lambda: project

    async def run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport) as client:
            files = FilesClient(client, "http://t")
            return (
                await files.list_files("tasks"),
                await files.list_files("agents"),
                await files.list_files("workbench"),
            )

    tasks, agents, workbench = asyncio.run(run())
    assert tasks == (["b.md", "sub/a.md"], None)
    assert agents == ([], None)
    assert workbench[0] is None and workbench[1]
