from pathlib import Path
from typing import Any

# Loads ~/.env and ~/VisualAgentForge/.env into the process environment
# (see config.py) before anything else reads settings
from visual_agent_forge import APP_VERSION, SOURCE_URL
from visual_agent_forge.config import settings

settings.VAF_DIR.mkdir(parents=True, exist_ok=True)

import os

# NiceGUI keeps the UI's storage in .nicegui under the folder VAF was
# started from: a .nicegui wherever one starts it, and an error when that
# folder is not writable (another user's home). It reads the path on import.
os.environ.setdefault("NICEGUI_STORAGE_PATH", str(settings.VAF_DIR / ".nicegui"))

from contextlib import asynccontextmanager

from fastapi import FastAPI
from nicegui import app as nicegui_app
from nicegui import ui

from visual_agent_forge.backend.api.errors import install_error_handlers
from visual_agent_forge.backend.api.v1.router import api_router
from visual_agent_forge.backend.core import host_check
from visual_agent_forge.backend.core.database import (
    enable_orphan_cleanup,
    close_all_engines,
)
from visual_agent_forge.backend.core.logger import logger, setup_logger
from visual_agent_forge.backend.services.flows import trigger_webhook
from visual_agent_forge.backend.services.flows.trigger_service import trigger_service
from visual_agent_forge.frontend.components.file_browser import FileBrowser
from visual_agent_forge.frontend.components.file_preview import FilePreview
from visual_agent_forge.frontend.components.project_selector import (
    open_project_dialog,
    render_project_selector,
)
from visual_agent_forge.frontend.project_workspace import ProjectKeyring, ProjectWorkspace, storage_secret
from visual_agent_forge.frontend.api_clients.ollama_api_client import OllamaClient
from visual_agent_forge.frontend.components.agent_inspector import AgentInspectorEditor
from visual_agent_forge.frontend.components import project_events
from visual_agent_forge.frontend.components.chat_ui import ChatUI
from visual_agent_forge.frontend.components.view_memory import forget, recall, remember
from visual_agent_forge.frontend.components.dashboard import DashboardUI
from visual_agent_forge.frontend.components.knowledge_chunks_ui import render_source
from visual_agent_forge.frontend.components.knowledge_ui import KnowledgeUI
from visual_agent_forge.frontend.components.event_bus import bus
from visual_agent_forge.frontend.components.trico_welcome import render_welcome
from visual_agent_forge.frontend.components.flow_ui import FlowUI
from visual_agent_forge.frontend.components.model_setup import ModelSetupBanner
from visual_agent_forge.frontend.components.task_inspector import TaskInspectorEditor
from visual_agent_forge.frontend.components.skill_inspector import SkillInspectorEditor
from visual_agent_forge.frontend.components.skills_ui import SkillsUI
from visual_agent_forge.frontend.components.tasks_ui import TasksUI
from visual_agent_forge.frontend.components.agents_ui import AgentsUI
from visual_agent_forge.frontend.components.frontmatter_form import (
    FrontmatterForm,
)

# Views that use the inspector column for their own content
VIEWS_WITH_OWN_INSPECTOR = ("dashboard", "knowledge", "skills", "tasks", "agents")
KNOWN_VIEWS = ("dashboard", "trico", "workbench", "flows", "agents", "tasks", "skills", "knowledge")
# The companion: a chat of its own, fixed agent and session, no selectors (in
# the Workbench it was easy to go on in his session with another agent).
# Shown when the project has the agent.
COMPANION = "trico"
# Sidebar width in px (Quasar's default was 300); MAIN_GIVES keeps the main
# view as wide as before: 55 % of the 300-80 px won are 44 px
SIDEBAR_WIDTH = 220
MAIN_GIVES = round(0.55 * (300 - SIDEBAR_WIDTH))
# Below the dashboard, the sidebar: first what you work with (Trico, when
# the project has him, then your documents and your flows), below a line
# the forge, the workshop where agents, tasks and skills are tried and
# shaped. (title or None, tooltip, [(label, icon, view)])
SIDEBAR_GROUPS = (
    (None, "Your documents, and the flows that do the work (also a flow that builds flows)", (
        ("Knowledge", "menu_book", "knowledge"),
        ("Flows", "account_tree", "flows"),
    )),
    ("The Forge", "The workshop: talk to agents, shape them, give them tasks and skills", (
        ("Workbench", "build", "workbench"),
        ("Agents", "smart_toy", "agents"),
        ("Tasks", "assignment", "tasks"),
        ("Skills", "extension", "skills"),
    )),
)
# The very first start: just chat. Later the view used last opens again
# (except the dashboard, reached from its icon).
FIRST_VIEW = COMPANION  # a chat is what most people expect first
FIRST_VIEW_WITHOUT_COMPANION = "workbench"

# Projects known to the UI (API keys in settings.PROJECT_KEYS_JSON); one
# API client and job/flow-run store per project
projects = ProjectWorkspace(ProjectKeyring(settings.PROJECT_KEYS_JSON))

@asynccontextmanager
async def lifespan(app: FastAPI):

    log_path = settings.LOG_FILE
    log_path.parent.mkdir(parents=True, exist_ok=True)
    setup_logger(log_file=log_path)
    logger.info("Visual Agent Forge Backend starting up...")
    # Each project's database is cleaned up after a stop when it is first
    # opened, not all of them now (most may not be used in this session)
    enable_orphan_cleanup()
    # Flows with switched-on triggers start on their own while the server runs
    trigger_webhook.mask_access_log()  # hook tokens never appear in the access log
    await trigger_service.start()
    yield
    await trigger_service.stop()
    close_all_engines()
    logger.info("Visual Agent Forge Backend shutting down...")

app = FastAPI(title="Visual Agent Forge API", version=APP_VERSION, lifespan=lifespan)
app.include_router(api_router, prefix="/api/v1")
# Only requests addressed to this VAF's own names (DNS rebinding, see host_check)
app.add_middleware(host_check.HostCheck, allowed=host_check.configured_hosts())

assets_dir = Path(__file__).resolve().parent / "assets"
if assets_dir.exists():
    nicegui_app.add_static_files('/assets', str(assets_dir))

install_error_handlers(app)


@app.get("/health", tags=["system"])
async def health_check():
    return {"status": "ok"}


@ui.page('/')
async def main_dashboard(flow: str | None = None, run: str | None = None):
    """`?flow=<id>&run=<execution id>` opens that flow run in Flows, e.g. the
    builder panel's build run in a second tab: that tab remembers nothing,
    so the first one comes back where it was."""
    ui.colors(primary='#0284c7')
    # Quasar's tooltips are 10px: too small for the editor's help texts
    ui.add_css(".q-tooltip { font-size: 13px; line-height: 1.4; max-width: 28rem; }")

    bundle = await projects.active()
    api_client = bundle.api_client if bundle else None
    agent_ids, _ = await api_client.agents.fetch_available() if api_client else ([], None)
    has_companion = COMPANION in (agent_ids or [])

    def companion_header() -> None:
        with ui.row().classes("items-center gap-2 flex-1 min-w-0 no-wrap"):
            ui.icon("face", size="sm").classes("text-sky-600")
            ui.label(COMPANION.capitalize()).classes("text-sm font-bold text-slate-700")
            ui.label("one ongoing conversation; he remembers you").classes(
                "text-xs text-slate-500 truncate"
            )

    # State variable for active view tracking
    active_view: dict[str, object] = {"name": "dashboard"}

    # Dynamic UI container references
    main_view_container: ui.column | None = None
    inspector_panel: ui.column | None = None
    # What the inspector shows; defined here, not after the no-project page
    # returns: a view switch there read it before it existed (NameError)
    inspector_state: dict[str, Any] = {"open": None}

    editors: dict[str, Any] = {}

    def prefill_companion(text: str) -> None:
        component = active_view.get("component")
        if isinstance(component, ChatUI):
            component.prefill(text)

    async def set_inspector(view_name: str) -> None:
        """The dashboard (system information, statistics) and the knowledge
        view (chunks of a file) fill the inspector column themselves; leaving
        them brings back the default agent's file."""
        # Every view has the same columns (the chat 55 %, the inspector beside
        # it): Trico's had the full width, and a file he showed in the
        # inspector pushed the page sideways. Beside him: his own file.
        if view_name == COMPANION:
            # What he can do and where the project stands, until he shows
            # something there; his file is one click away
            await render_welcome(inspector_panel, api_client, on_prompt=prefill_companion,
                                 on_file=lambda: bus.emit("open_inspector", {"mode": "agent_config",
                                                                             "agent_id": COMPANION}))
            inspector_state["open"] = ("trico_welcome", None)
            inspector_panel.set_visibility(True)
        elif view_name in VIEWS_WITH_OWN_INSPECTOR:
            inspector_panel.clear()
            inspector_state["open"] = ("system", None)
            inspector_panel.set_visibility(True)
        elif view_name == "flows":
            pass  # the view shows its flow or a run's result once it has loaded
        elif (inspector_state.get("open") in (("system", None), ("agent_config", COMPANION),
                                              ("trico_welcome", None), None)
              # The Flows view's panels belong to it (and its controller is gone)
              or inspector_state["open"][0] in ("flow_result", "flow_config", "flow_builder")):
            await editors["agent"].render(agent_id="vaf_default")
            inspector_state["open"] = ("agent_config", "vaf_default")
            inspector_panel.set_visibility(True)
        # Shown by the page, not opened by the user: a flow result may replace it
        inspector_state["explicit"] = False

    async def open_target(target: dict[str, Any]) -> None:
        """A dashboard row: the flow run in Flows or the session in the Workbench."""
        view = target.pop("view")
        await switch_view(view, **target)

    def bar_state(view: str, project_id: str) -> dict | None:
        """The Run/Edit mode and its agents of the Agents/Tasks/Skills view."""
        remembered = recall(f"{view}_bar", project_id)
        return remembered if isinstance(remembered, dict) else None

    async def switch_view(view_name: str, **target: Any) -> None:
        """Swaps out the active UI component inside main_view_container.
        `target` opens a given session (workbench) or run (flows)."""
        if not main_view_container or bundle is None:
            # No project yet: the welcome card stays (the sidebar's entries
            # raised errors there)
            return

        active_view["name"] = view_name
        transient = bool(target.pop("transient", False))
        if bundle and not transient:
            # After a reload (e.g. a restart with VAF_ENV=development) the
            # page opens this view again instead of the dashboard
            remember("last_view", bundle.project.id, view_name)
        # Let the previous view release process-wide resources (e.g. ChatUI's
        # job store subscription) before its elements are deleted.
        previous = active_view.get("component")
        if previous is not None and hasattr(previous, "dispose"):
            previous.dispose()
        main_view_container.clear()

        await set_inspector(view_name)
        with main_view_container:
            if view_name == "workbench":
                chat_target = {k: v for k, v in target.items() if k in ("session_id", "agent_id") and v}
                project_id = bundle.project.id
                # Session and agent as left, unless a target names them (the
                # dashboard or a flow result opens a session)
                for key, view_key in (("session_id", "workbench"), ("agent_id", "workbench_agent")):
                    remembered = recall(view_key, project_id)
                    if key not in chat_target and isinstance(remembered, str) and remembered and "/" not in remembered:
                        chat_target[key] = remembered
                chat = ChatUI(
                    api_client=api_client, job_store=bundle.job_store,
                    # A sub-session opened from the dashboard (for audit) is not the session
                    # to come back to: the selectors list none
                    on_session_change=lambda sid, pid=project_id: "/" in sid or remember("workbench", pid, sid),
                    on_agent_change=lambda aid, pid=project_id: remember("workbench_agent", pid, aid),
                    **chat_target,
                )
                active_view["component"] = chat
                chat.render()
                await chat.initialize()
            elif view_name == "flows":
                project_id = bundle.project.id
                # A run asked for (a dashboard row) is shown as it is; the
                # run open last gives way to a newer one that is active
                asked_for_run = bool(target.get("execution_id"))
                if not target.get("flow_id"):
                    remembered = recall("flows", project_id)
                    if isinstance(remembered, dict):
                        target = {**target, **remembered}
                flow = FlowUI(
                    api_client=api_client,
                    run_store=bundle.flow_run_store,
                    flow_id=target.get("flow_id"),
                    execution_id=target.get("execution_id"),
                    on_state_change=(lambda state: None) if transient else
                    (lambda state, pid=project_id: remember("flows", pid, state)),
                    draft=target.get("draft"),
                    builder_runs=recall("flow_builder_runs", project_id) or {},
                    on_builder_run=lambda runs, pid=project_id: remember("flow_builder_runs", pid, runs),
                    unsaved=recall("flow_unsaved", project_id) or {},
                    on_unsaved=lambda texts, pid=project_id: (
                        remember("flow_unsaved", pid, texts) if texts else forget("flow_unsaved", pid)),
                    prefer_active=not asked_for_run,
                    show_triggers=bool(target.get("show_triggers")),
                )
                active_view["component"] = flow
                flow.render()
                await flow.initialize()
            elif view_name == COMPANION:
                config, _ = await api_client.agents.fetch_config(COMPANION)
                chat = ChatUI(
                    api_client=api_client, job_store=bundle.job_store,
                    agent_id=COMPANION, session_id=(config.session if config else None) or COMPANION,
                    fixed=True, task_button=False, header=companion_header, show_beside=True,
                )
                active_view["component"] = chat
                chat.render()
                await chat.initialize()
            elif view_name == "agents":
                project_id = bundle.project.id
                remembered = recall("agents", project_id)
                agents_view = AgentsUI(
                    api_client=api_client, job_store=bundle.job_store,
                    state=remembered if isinstance(remembered, dict) else None,
                    on_state_change=lambda state, pid=project_id: remember("agents", pid, state),
                    bar_state=bar_state("agents", project_id),
                    on_bar_state=lambda st, pid=project_id: remember("agents_bar", pid, st),
                    agent_text=agent_editor.text_of,
                )
                active_view["component"] = agents_view
                agents_view.render()
                await agents_view.initialize()
            elif view_name == "tasks":
                project_id = bundle.project.id
                remembered = recall("tasks", project_id)
                tasks_view = TasksUI(
                    api_client=api_client, job_store=bundle.job_store,
                    state=remembered if isinstance(remembered, dict) else None,
                    on_state_change=lambda state, pid=project_id: remember("tasks", pid, state),
                    bar_state=bar_state("tasks", project_id),
                    on_bar_state=lambda st, pid=project_id: remember("tasks_bar", pid, st),
                    task_text=task_editor.text_of,
                )
                active_view["component"] = tasks_view
                tasks_view.render()
                await tasks_view.initialize()
            elif view_name == "skills":
                project_id = bundle.project.id
                skill = target.get("skill") or recall("skills", project_id)
                skills_view = SkillsUI(
                    api_client=api_client, job_store=bundle.job_store,
                    skill=skill if isinstance(skill, str) else None,
                    on_skill_change=lambda name, pid=project_id: remember("skills", pid, name),
                    skill_text=skill_editor.text_of,
                    bar_state=bar_state("skills", project_id),
                    on_bar_state=lambda st, pid=project_id: remember("skills_bar", pid, st),
                )
                active_view["component"] = skills_view
                skills_view.render()
                await skills_view.initialize()
            elif view_name == "knowledge":
                knowledge = KnowledgeUI(api_client=api_client, side=inspector_panel)
                active_view["component"] = knowledge
                knowledge.render()
                await knowledge.initialize()
            elif view_name == "dashboard":
                dashboard = DashboardUI(api_client=api_client, on_open=open_target, side=inspector_panel)
                active_view["component"] = dashboard
                dashboard.render()
                await dashboard.initialize()

    # 1. SIDEBAR
    # As wide as its longest entry (Knowledge) needs: the room goes to the
    # inspector, which edits agents, tasks and texts
    with ui.left_drawer(value=True).props(f'width={SIDEBAR_WIDTH}').classes(
            'bg-slate-50 border-r border-slate-200 p-4 flex flex-col justify-between'):
        with ui.column().classes('w-full gap-4 items-stretch'):
            ui.image('/assets/img/vaf_logo.png').classes(
                'w-full h-auto object-contain py-2 border-b border-slate-200')

            # The dashboard is the overview of the project: an icon beside it
            with ui.row().classes('w-full items-center gap-1 no-wrap'):
                with ui.button(icon='dashboard', on_click=lambda: switch_view('dashboard')).props(
                    'flat round color=grey-8'
                ).classes('flex-none').tooltip('Dashboard: what runs, what waits for you, the log'):
                    # Review steps and approvals waiting for a person
                    waiting_badge = ui.badge('', color='warning').props('floating rounded')
                    waiting_badge.set_visibility(False)
                    waiting_badge.tooltip('Waiting for you: review steps and approvals')
                with ui.element('div').classes('flex-1 min-w-0'):
                    render_project_selector(projects, bundle.project.id if bundle else None)

            ui.separator()

            def nav(label: str, icon: str, view: str) -> ui.button:
                return ui.button(label, icon=icon, on_click=lambda: switch_view(view)).props(
                    'flat align=left color=grey-9'
                ).classes('w-full ml-1 rounded-lg hover:bg-slate-200/60')

            for index, (title, hint, entries) in enumerate(SIDEBAR_GROUPS):
                if index:
                    ui.separator()
                with ui.column().classes('w-full gap-1'):
                    if title:
                        ui.label(title.upper()).classes(
                            'text-[10px] font-bold text-slate-400 tracking-wider pl-3'
                        ).tooltip(hint)
                    # The companion first: the friendliest way in
                    if index == 0 and has_companion:
                        nav(COMPANION.capitalize(), 'face', COMPANION).tooltip(
                            'Talk with Trico: he gets to know you and remembers you, one ongoing conversation'
                        )
                    for label, icon, view in entries:
                        nav(label, icon, view)

            ui.separator()

        # The AGPL asks that people using VAF over a network can get its source
        ui.link(f'v{APP_VERSION} · source', SOURCE_URL, new_tab=True).classes(
            'text-xs text-slate-400 text-center w-full no-underline hover:text-slate-600'
        ).tooltip('Visual Agent Forge is free software (AGPL-3.0-or-later): its source code')

    # Ollama down or configured models missing: a banner with Pull buttons.
    # Loaded after the page is shown (an unreachable Ollama host takes seconds).
    setup_box = ui.column().classes("w-full px-2 pt-2 gap-0")
    setup_box.set_visibility(False)
    model_banner = ModelSetupBanner(setup_box)
    ui.timer(0.1, model_banner.load, once=True)

    # 2. MAIN WORKSPACE (55 / 45 Split)
    with ui.row().classes('w-full h-[calc(100vh-50px)] p-2 bg-slate-50 gap-2 items-stretch no-wrap justify-start'):
        # Left Column: Dynamic Main View (ChatUI or FlowUI) - 55% width
        # The same width as with the wider sidebar before: what the sidebar
        # gave up goes to the inspector
        main_view_container = ui.column().classes(f'w-[calc(55%-{MAIN_GIVES}px)] h-full flex-none')

        # Right Column: Inspector Panel (45% width minus gap)
        inspector_panel = ui.column().classes(
            f'w-[calc(45%+{MAIN_GIVES}px-0.5rem)] h-full bg-white border border-slate-200 rounded-lg p-4 '
            'flex-none gap-3 items-stretch'
        )

    if bundle is None:
        # No project yet: nothing else can work without one
        inspector_panel.set_visibility(False)
        with main_view_container:
            with ui.card().classes("w-full p-6 gap-3 items-start"):
                ui.label("Welcome to Visual Agent Forge").classes("text-lg font-bold")
                ui.label(
                    "Create your first project. It comes with the agents for chat and Trico; tick the "
                    "example packs you want to start from (Mail, Documents, Tables …)."
                ).classes("text-sm text-slate-600")
                ui.button("Create project", icon="add_circle",
                          on_click=lambda: open_project_dialog(projects)).props("color=primary")
        return

    async def update_waiting_badge() -> None:
        data, err = await api_client.dashboard.get(days=1, limit=1)
        if err or data is None:
            return
        waiting = data.counts.waiting
        waiting_badge.set_text(str(waiting))
        waiting_badge.set_visibility(waiting > 0)

    # Counted again when the server says something began or stopped waiting
    badge_stale = {"value": True}

    def note_waiting(event: Any) -> None:
        if event is None or event.kind == "waiting_changed":
            badge_stale["value"] = True

    async def apply_waiting() -> None:
        if badge_stale["value"]:
            badge_stale["value"] = False
            await update_waiting_badge()

    events = project_events.of(api_client)
    events.subscribe(note_waiting)
    ui.context.client.on_delete(lambda: events.unsubscribe(note_waiting))
    ui.timer(0.5, apply_waiting)

    # Instantiate the editor manager
    agent_editor = AgentInspectorEditor(
        container=inspector_panel,
        api_client=api_client,
        ollama_client_cls=OllamaClient,
        card_cls=FrontmatterForm
    )
    editors["agent"] = agent_editor

    task_editor = TaskInspectorEditor(
        container=inspector_panel, api_client=api_client, card_cls=FrontmatterForm
    )
    skill_editor = SkillInspectorEditor(
        container=inspector_panel, api_client=api_client, card_cls=FrontmatterForm
    )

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
            "flow_result": data.get("execution_id"),
            "flow_builder": data.get("flow_id"),
            "skill_config": data.get("skill_id"),
            "file_preview": f"{data.get('folder')}/{data.get('path')}",
            "knowledge_source": f"{data.get('path')}#{data.get('chunk_id')}",
            "file_browser": f"{data.get('area')}/{data.get('path') or ''}",
        }.get(mode, data.get("agent_id", "vaf_default"))
        auto = bool(data.get("auto"))

        if auto:
            # A finished run shows its result by itself, but never over a
            # file the user opened (it may have unsaved edits)
            current = inspector_state.get("open")
            if inspector_panel.visible and inspector_state.get("explicit") and current and current[0] != "flow_result":
                if data.get("on_skipped"):
                    data["on_skipped"]()
                return
        elif inspector_panel.visible and inspector_state.get("open") == (mode, target) and "content" not in data and not data.get("keep_open"):
            # Same file already open -> toggle close; otherwise load it
            inspector_panel.set_visibility(False)
            inspector_state["open"] = None
            return
        if mode == "flow_result" and data.get("controller"):
            inspector_state["result"] = data  # what a preview opened from it goes back to
            await data["controller"].render_result(inspector_panel)
        elif mode == "file_preview":
            # A document opened from a run's result: its close button goes
            # back to that result instead of closing the panel
            current = inspector_state.get("open")
            result = inspector_state.get("result") if current and current[0] == "flow_result" else None
            back = None
            if result is not None:
                async def back(result: dict = result) -> None:
                    await handle_open_inspector({**result, "auto": False, "keep_open": True})
            await FilePreview(inspector_panel, api_client, data["folder"], data["path"], on_back=back).render()
        elif mode == "file_browser":
            await FileBrowser(inspector_panel, api_client, data.get("area") or "workbench", data.get("path") or "").render()
        elif mode == "knowledge_source":
            await render_source(inspector_panel, api_client, data["path"], data.get("chunk_id"))
        elif mode == "flow_builder" and data.get("controller"):
            await data["controller"].render_builder(inspector_panel)
        elif mode == "flow_config" and data.get("controller"):
            await data["controller"].render_inspector(inspector_panel, FrontmatterForm)
        elif mode == "task_config" and target:
            await task_editor.render(task_id=target, content=data.get("content"))
        elif mode == "skill_config" and target:
            # "content": a SKILL.md taken over from a chat answer
            await skill_editor.render(skill_id=target, content=data.get("content"))
        else:
            await agent_editor.render(agent_id=target, content=data.get("content"))
        inspector_state["open"] = (mode, target)
        inspector_state["explicit"] = not auto and mode != "flow_result"
        inspector_panel.set_visibility(True)

    async def handle_close_flow_result(data: dict):
        """Flows shows a flow or run without a result: the inspector shows
        that flow (instead of another run's result or what the page put
        there), but never replaces what the user opened (a task taken
        over, the builder)."""
        try:
            sender = ui.context.client
        except RuntimeError:
            sender = None
        if sender is not None and sender is not page_client:
            return
        current = inspector_state.get("open")
        flow_id, controller = data.get("flow_id"), data.get("controller")
        if current and current[0] == "flow_result" and current[1] == data.get("keep"):
            return
        if current == ("flow_config", flow_id):
            return
        if inspector_state.get("explicit") and current and current[0] not in ("flow_result", "flow_config"):
            return
        if controller is not None and flow_id:
            await controller.render_inspector(inspector_panel, FrontmatterForm)
            inspector_state["open"] = ("flow_config", flow_id)
        else:
            await editors["agent"].render(agent_id="vaf_default")
            inspector_state["open"] = ("agent_config", "vaf_default")
        inspector_state["explicit"] = False
        inspector_panel.set_visibility(True)

    async def handle_switch_view(data: dict):
        """Another view asks to show a view (e.g. a flow result's session in
        the Workbench). Process-wide bus: only this page's events."""
        try:
            sender = ui.context.client
        except RuntimeError:
            sender = None
        if sender is not None and sender is not page_client:
            return
        target = dict(data)
        await switch_view(target.pop("view"), **target)

    # Register EventBus listeners
    bus.on("open_inspector", handle_open_inspector)
    bus.on("switch_view", handle_switch_view)
    bus.on("close_flow_result", handle_close_flow_result)
    page_client.on_delete(lambda: bus.off("open_inspector", handle_open_inspector))
    page_client.on_delete(lambda: bus.off("switch_view", handle_switch_view))
    page_client.on_delete(lambda: bus.off("close_flow_result", handle_close_flow_result))

    # Initial view load: the view used last in this project, else the
    # Workbench. After the bus handlers: views open their inspector at start.
    last_view = recall("last_view", bundle.project.id) if bundle else None
    # The dashboard is a look at the project, not a place to come back to
    usable = last_view in KNOWN_VIEWS and last_view != "dashboard" and (last_view != COMPANION or has_companion)
    first = FIRST_VIEW if has_companion else FIRST_VIEW_WITHOUT_COMPANION
    if flow and bundle:
        await switch_view("flows", flow_id=flow, execution_id=run, transient=True)
    else:
        await switch_view(last_view if usable else first)


# NiceGUI reloads a page whose connection was gone longer than this. While
# a local model keeps the machine busy the browser can miss a few seconds;
# the default (3 s) then reloads the page in the middle of a run.
RECONNECT_TIMEOUT = 15.0

ui.run_with(
    app,
    title="Visual Agent Forge",
    storage_secret=storage_secret(settings.STORAGE_SECRET_FILE),
    reconnect_timeout=RECONNECT_TIMEOUT,
)

if __name__ in {"__main__", "__mp_main__"}:
    import uvicorn

    from visual_agent_forge.config import PACKAGE_DIR
    from visual_agent_forge.launcher import api_port

    # Development entry point; the launcher (`visual-agent-forge`) is the normal one
    uvicorn.run("visual_agent_forge.frontend.main:app", host="127.0.0.1", port=api_port(),
                reload=True, reload_dirs=[str(PACKAGE_DIR)], access_log=settings.ACCESS_LOG)