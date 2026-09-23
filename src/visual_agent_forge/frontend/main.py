import sys
from typing import Any
from pathlib import Path

from dotenv import load_dotenv

# ---------------------------------------------------------------------------
# Level 1 & 2 Env Loading (Beim App-Start einmalig für den Prozess)
# ---------------------------------------------------------------------------
# 1. Level 1: User Home global fallback (~/.env)
root_dir = Path(__file__).resolve().parent.parent.parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

user_home = Path.home()
user_home_env = user_home / ".env"
if user_home_env.is_file():
    load_dotenv(dotenv_path=user_home_env, override=False)

workspace = user_home / "VisualAgentForge"
workspace.mkdir(parents=True, exist_ok=True)
workspace_env = workspace / ".env"

# 2. Level 2: App Root .env (VAF System-Einstellungen)
if workspace_env.is_file():
    load_dotenv(dotenv_path=workspace_env, override=True)

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from nicegui import app as nicegui_app
from nicegui import ui

from visual_agent_forge.backend.api.v1.router import api_router
from visual_agent_forge.backend.core.database import (
    cleanup_orphaned_jobs_all_projects,
    close_all_engines,
)
from visual_agent_forge.backend.core.logger import logger, setup_logger
from visual_agent_forge.backend.core.vaf_exceptions import (
    InvalidAPIKeyError,
    ProjectConfigError,
)
from visual_agent_forge.config import settings
from visual_agent_forge.frontend.components.project_selector import (
    open_project_dialog,
    render_project_selector,
)
from visual_agent_forge.frontend.project_workspace import ProjectKeyring, ProjectWorkspace
from visual_agent_forge.frontend.api_clients.ollama_api_client import OllamaClient
from visual_agent_forge.frontend.components.agent_inspector import AgentInspectorEditor
from visual_agent_forge.frontend.components.chat_ui import ChatUI
from visual_agent_forge.frontend.components.event_bus import bus
from visual_agent_forge.frontend.components.flow_ui import FlowUI
from visual_agent_forge.frontend.components.task_inspector import TaskInspectorEditor
from visual_agent_forge.frontend.components.frontmatter_card import (
    FlexibleFrontmatterCard,
)

# Projects known to the UI (API keys in settings.PROJECT_KEYS_JSON); one
# API client and job/flow-run store per project
projects = ProjectWorkspace(ProjectKeyring(settings.PROJECT_KEYS_JSON))

@asynccontextmanager
async def lifespan(app: FastAPI):

    log_path = workspace / "log" / "vaf.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    setup_logger(log_file=log_path)
    logger.info("Visual Agent Forge Backend starting up...")
    cleaned_jobs = cleanup_orphaned_jobs_all_projects()
    if cleaned_jobs > 0:
        logger.info(
            f"Startup cleanup complete: {cleaned_jobs} orphaned job(s) cancelled across all projects."
        )
    yield
    close_all_engines()
    logger.info("Visual Agent Forge Backend shutting down...")

app = FastAPI(title="Visual Agent Forge API", version="0.0.1", lifespan=lifespan)
app.include_router(api_router, prefix="/api/v1")

assets_dir = Path(__file__).resolve().parent / "assets"
if assets_dir.exists():
    nicegui_app.add_static_files('/assets', str(assets_dir))

@app.exception_handler(InvalidAPIKeyError)
async def invalid_api_key_handler(request: Request, exc: InvalidAPIKeyError):
    return JSONResponse(
        status_code=status.HTTP_401_UNAUTHORIZED,
        content={"detail": str(exc)},
    )

@app.exception_handler(ProjectConfigError)
async def project_config_handler(request: Request, exc: ProjectConfigError):
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": str(exc)},
    )


@app.get("/health", tags=["system"])
async def health_check():
    return {"status": "ok"}


@ui.page('/')
async def main_dashboard():
    ui.colors(primary='#0284c7')

    bundle = await projects.active()
    api_client = bundle.api_client if bundle else None

    # State variable for active view tracking
    active_view: dict[str, object] = {"name": "workbench"}

    # Dynamic UI container references
    main_view_container: ui.column | None = None

    async def switch_view(view_name: str) -> None:
        """Swaps out the active UI component inside main_view_container."""
        if not main_view_container:
            return

        active_view["name"] = view_name
        # Let the previous view release process-wide resources (e.g. ChatUI's
        # job store subscription) before its elements are deleted.
        previous = active_view.get("component")
        if previous is not None and hasattr(previous, "dispose"):
            previous.dispose()
        main_view_container.clear()

        with main_view_container:
            if view_name == "workbench":
                chat = ChatUI(api_client=api_client, job_store=bundle.job_store)
                active_view["component"] = chat
                chat.render()
                await chat.initialize()
            elif view_name == "flows":
                flow = FlowUI(api_client=api_client, run_store=bundle.flow_run_store)
                active_view["component"] = flow
                flow.render()
                await flow.initialize()

    # 1. SIDEBAR
    with ui.left_drawer(value=True).classes(
            'bg-slate-50 border-r border-slate-200 p-4 w-64 flex flex-col justify-between'):
        with ui.column().classes('w-full gap-4 items-stretch'):
            ui.image('/assets/img/vaf_logo.png').classes(
                'w-full h-auto object-contain py-2 border-b border-slate-200')

            render_project_selector(projects, bundle.project.id if bundle else None)

            ui.separator()

            with ui.column().classes('w-full gap-1'):
                ui.button('Agents', icon='smart_toy').props('flat align=left color=grey-9').classes(
                    'w-full ml-1 rounded-lg hover:bg-slate-200/60')

                ui.button('Tasks', icon='assignment').props('flat align=left color=grey-9').classes(
                    'w-full ml-1 rounded-lg hover:bg-slate-200/60')

                ui.button('Flows', icon='account_tree', on_click=lambda: switch_view('flows')).props(
                    'flat align=left color=grey-9'
                ).classes('w-full ml-1 rounded-lg hover:bg-slate-200/60')

                ui.button('Workbench', icon='build', on_click=lambda: switch_view('workbench')).props(
                    'flat align=left color=grey-9'
                ).classes('w-full ml-1 rounded-lg hover:bg-slate-200/60')

                ui.button('Skills', icon='extension').props('flat align=left color=grey-9').classes(
                    'w-full ml-1 rounded-lg hover:bg-slate-200/60')

                ui.button('Knowledge', icon='menu_book').props('flat align=left color=grey-9').classes(
                    'w-full ml-1 rounded-lg hover:bg-slate-200/60')

            ui.separator()

        ui.label('v1.0.0').classes('text-xs text-slate-400 text-center w-full')

    # 2. MAIN WORKSPACE (55 / 45 Split)
    with ui.row().classes('w-full h-[calc(100vh-50px)] p-2 bg-slate-50 gap-2 items-stretch no-wrap justify-start'):
        # Left Column: Dynamic Main View (ChatUI or FlowUI) - 55% width
        main_view_container = ui.column().classes('w-[55%] h-full flex-none')

        # Right Column: Inspector Panel (45% width minus gap)
        inspector_panel = ui.column().classes(
            'w-[calc(45%-0.5rem)] h-full bg-white border border-slate-200 rounded-lg p-4 flex-none gap-3 items-stretch'
        )

    if bundle is None:
        # No project yet: nothing else can work without one
        inspector_panel.set_visibility(False)
        with main_view_container:
            with ui.card().classes("w-full p-6 gap-3 items-start"):
                ui.label("Welcome to Visual Agent Forge").classes("text-lg font-bold")
                ui.label(
                    "Create your first project. It comes with example agents, tasks, "
                    "skills and flows to start from."
                ).classes("text-sm text-slate-600")
                ui.button("Create project", icon="add_circle",
                          on_click=lambda: open_project_dialog(projects)).props("color=primary")
        return

    # Initial view load
    await switch_view('workbench')

    # Instantiate the editor manager
    agent_editor = AgentInspectorEditor(
        container=inspector_panel,
        api_client=api_client,
        ollama_client_cls=OllamaClient,
        card_cls=FlexibleFrontmatterCard
    )

    task_editor = TaskInspectorEditor(
        container=inspector_panel, api_client=api_client, card_cls=FlexibleFrontmatterCard
    )
    inspector_state: dict[str, Any] = {"open": ("agent_config", "default_agent")}

    # Initial load of default agent content
    await agent_editor.render(agent_id="default_agent")

    page_client = ui.context.client

    async def handle_open_inspector(data: dict):
        """
        EventBus listener to toggle or switch mode inside inspector panel.
        The bus is process-wide: only react to events emitted by this page.
        """
        try:
            sender = ui.context.client
        except RuntimeError:
            sender = None
        if sender is not None and sender is not page_client:
            return
        mode = data.get("mode", "agent_config")
        target = {
            "task_config": data.get("task_id"),
            "flow_config": data.get("flow_id"),
        }.get(mode, data.get("agent_id", "default_agent"))

        # Same file already open -> toggle close; otherwise load it
        if inspector_panel.visible and inspector_state.get("open") == (mode, target):
            inspector_panel.set_visibility(False)
            inspector_state["open"] = None
            return
        if mode == "flow_config" and data.get("controller"):
            await data["controller"].render_inspector(inspector_panel, FlexibleFrontmatterCard)
        elif mode == "task_config" and target:
            await task_editor.render(task_id=target)
        else:
            await agent_editor.render(agent_id=target)
        inspector_state["open"] = (mode, target)
        inspector_panel.set_visibility(True)

    # Register EventBus listener
    bus.on("open_inspector", handle_open_inspector)
    page_client.on_delete(lambda: bus.off("open_inspector", handle_open_inspector))


ui.run_with(app, title="Visual Agent Forge", storage_secret="visual_agent_forge_secret_key")

if __name__ in {"__main__", "__mp_main__"}:
    import uvicorn

    uvicorn.run("visual_agent_forge.frontend.main:app", host="127.0.0.1", port=8000, reload=True)