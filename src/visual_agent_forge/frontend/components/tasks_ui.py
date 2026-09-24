"""
Visual Agent Forge - Tasks view
===============================
Trying and editing tasks: choose a task and the agent that works on it,
fill in the task's inputs and run it — like a flow step: the task's prompt
with the inputs and its answer format (JSON with a schema is enforced).
Follow-up questions are ordinary chat messages. Each task has its own chat
session (`task-<id>`); the task file is edited in the task inspector.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from nicegui import ui

from visual_agent_forge.frontend.components.builder import BUILDER, builder_toggle, ensure_builder, show_toggle
from visual_agent_forge.frontend.components.chat_ui import ChatUI
from visual_agent_forge.frontend.components.chat_ui.task_prompt import input_fields, missing_inputs
from visual_agent_forge.frontend.components.definition_files import (
    DEFINITIONS_CHANGED,
    add_button,
    create_definition,
    definition_slug,
    is_own_event,
)
from visual_agent_forge.frontend.components.event_bus import bus
from visual_agent_forge.frontend.components.flow_ui.step_card import FormFields
from visual_agent_forge.schemas.tasks import TaskSummary

DEFAULT_AGENT = "default_agent"


def session_for(task_id: str | None) -> str:
    return f"task-{definition_slug(task_id or 'none')}"


def run_label(task: TaskSummary, inputs: dict[str, Any]) -> str:
    """What the chat shows for a run until the history has the prompt."""
    lines = [f"▶ Task **{task.name}**"] + [f"- {k}: {v}" for k, v in inputs.items()]
    return "\n".join(lines)


class TasksUI:
    def __init__(
        self,
        api_client: Any,
        job_store: Any,
        state: dict[str, str] | None = None,
        on_state_change: Callable[[dict[str, str]], None] | None = None,
    ):
        """`state` is {"task": id, "agent": name} remembered from last time."""
        state = state or {}
        self.api_client = api_client
        self.task_id: str | None = state.get("task")
        self.agent_id = state.get("agent") or DEFAULT_AGENT
        self.on_state_change = on_state_change
        self.tasks: dict[str, TaskSummary] = {}
        self.task_select: ui.select | None = None
        self.agent_select: ui.select | None = None
        self.form_box: ui.column | None = None
        self.form: FormFields | None = None
        self.error: ui.label | None = None
        # ✎: chat messages go to vaf_builder (writes the task); ▶ still runs with agent_id
        self.writing = False
        self.builder_button: ui.button | None = None
        self.chat = ChatUI(
            api_client=api_client, job_store=job_store, agent_id=self.agent_id,
            session_id=session_for(self.task_id), header=self._header, fixed=True,
            above_feed=self._form_area, feed_height="h-[calc(100vh-390px)]", task_button=False,
        )
        self._client: Any = None

    def render(self) -> None:
        self._client = ui.context.client
        bus.on(DEFINITIONS_CHANGED, self._on_definitions_changed)
        self.chat.render()

    def dispose(self) -> None:
        bus.off(DEFINITIONS_CHANGED, self._on_definitions_changed)
        self.chat.dispose()

    async def initialize(self) -> None:
        await self._load_agents()
        await self._load_tasks()
        if self.task_id not in self.tasks:
            self.task_id = next(iter(self.tasks), None)
        if self.task_select:
            self.task_select.set_value(self.task_id)
        self.chat.session_id = session_for(self.task_id)
        self._build_form()
        await self.chat.initialize()
        self._open_inspector(keep_open=True)

    # --- top bar and form --------------------------------------------------

    def _header(self) -> None:
        self.task_select = (
            ui.select({}, label="Task", with_input=True, on_change=lambda e: self._select_task(e.value))
            .props("dense options-dense outlined bg-white")
            .classes("flex-[1.5] min-w-[200px]")
        )
        with self.task_select.add_slot("append"):
            ui.button(icon="preview").props("flat round dense color=primary size=sm").tooltip(
                "Open the task in the inspector"
            ).on("click.stop", lambda: self._open_inspector())
            add_button("New task").on("click.stop", self._new_task)
        self.agent_select = (
            ui.select([self.agent_id], value=self.agent_id, label="Agent",
                      on_change=lambda e: self._select_agent(e.value))
            .props("dense options-dense outlined bg-white")
            .classes("flex-1 min-w-[150px]")
        )
        with self.agent_select.add_slot("append"):
            ui.button(icon="preview").props("flat round dense color=primary size=sm").tooltip(
                "Open the agent in the inspector"
            ).on("click.stop", lambda: bus.emit("open_inspector", {"mode": "agent_config", "agent_id": self.agent_id}))
            add_button("New agent").on("click.stop", self._new_agent)
        self.builder_button = builder_toggle(self._toggle_builder)
        show_toggle(self.builder_button, False, self.agent_id)

    def _form_area(self) -> None:
        # Not height-limited: the Run button must never slide under the chat
        with ui.card().classes("w-full p-3 gap-2 shadow-xs flex-none"):
            with ui.row().classes("w-full items-center gap-3 no-wrap"):
                self.form_box = ui.column().classes("flex-1 min-w-0 gap-2")
                # Looks like the chat's stop button
                with ui.row().classes(
                    "items-center bg-white border border-slate-300 rounded-md p-1 shadow-xs flex-none"
                ):
                    ui.button(icon="play_arrow", on_click=self._run).props(
                        "flat round dense color=primary size=md"
                    ).tooltip("Run the task like a flow step: its prompt with these inputs and its answer format")
            self.error = ui.label("").classes("text-xs text-rose-600 empty:hidden")

    def _build_form(self) -> None:
        if not self.form_box:
            return
        self.form_box.clear()
        self.form = None
        if self.error:
            self.error.set_text("")
        task = self.tasks.get(self.task_id or "")
        with self.form_box:
            if task is None:
                ui.label("No task yet: create one with ⊕.").classes("text-xs text-slate-500")
                return
            facts = [task.description] if task.description else []
            if task.output_format != "text":
                facts.append(f"Answer format: {task.output_format}")
            if facts:
                ui.label(" · ".join(facts)).classes("text-xs text-slate-600")
            if task.input_variables:
                # Side by side: several inputs must not push the chat's input bar away
                with ui.element("div").classes(
                    "w-full grid gap-2 grid-cols-[repeat(auto-fill,minmax(220px,1fr))]"
                ):
                    self.form = FormFields(input_fields(task))
            else:
                ui.label("This task has no inputs.").classes("text-xs text-slate-500")

    # --- data --------------------------------------------------------------

    async def _load_agents(self) -> None:
        agents, err = await self.api_client.agents.fetch_available()
        if err or not agents:
            return
        if self.agent_id not in agents:
            self.agent_id = DEFAULT_AGENT if DEFAULT_AGENT in agents else agents[0]
        if not self.writing:
            self.chat.agent_id = self.agent_id
        if self.agent_select:
            self.agent_select.set_options(list(agents), value=self.agent_id)

    async def _load_tasks(self) -> None:
        tasks, err = await self.api_client.tasks.list()
        if err:
            ui.notify(f"⚠️ Tasks error: {err}", color="warning")
        self.tasks = {t.task_id: t for t in tasks or []}
        if self.task_select:
            self.task_select.set_options(
                {t.task_id: t.name for t in self.tasks.values()},
                value=self.task_id if self.task_id in self.tasks else None,
            )

    def _remember(self) -> None:
        if self.on_state_change and self.task_id:
            self.on_state_change({"task": self.task_id, "agent": self.agent_id})

    # --- actions -----------------------------------------------------------

    async def _select_task(self, task_id: str | None) -> None:
        if not task_id or task_id == self.task_id:
            return
        self.task_id = task_id
        if self.task_select and self.task_select.value != task_id:
            self.task_select.set_value(task_id)  # also when chosen by the view, e.g. a new task
        self._remember()
        self._build_form()
        await self.chat._on_session_changed(session_for(task_id))
        self._open_inspector(keep_open=True)

    def _select_agent(self, agent_id: str | None) -> None:
        if agent_id:
            self.agent_id = agent_id
            if not self.writing:
                self.chat.agent_id = agent_id
            show_toggle(self.builder_button, self.writing, agent_id)
            self._remember()

    async def _toggle_builder(self) -> None:
        """✎: chat messages go to vaf_builder to write the task; again: back
        to the agent that runs it. ▶ always runs with the chosen agent."""
        if not self.writing:
            await ensure_builder(self.api_client)
            await self._load_agents()
        self.writing = not self.writing
        self.chat.agent_id = BUILDER if self.writing else self.agent_id
        show_toggle(self.builder_button, self.writing, self.agent_id)

    def _open_inspector(self, keep_open: bool = False) -> None:
        """The ◉ button toggles the inspector; choosing a task only opens it."""
        if self.task_id:
            bus.emit("open_inspector", {"mode": "task_config", "task_id": self.task_id, "keep_open": keep_open})

    async def _new_agent(self) -> None:
        options = list(self.agent_select.options) if self.agent_select else []
        slug = await create_definition(self.api_client, "agents", options)
        if not slug:
            return
        await self._load_agents()
        if self.agent_select:
            self.agent_select.set_value(slug)
        bus.emit("open_inspector", {"mode": "agent_config", "agent_id": slug})

    async def _new_task(self) -> None:
        slug = await create_definition(self.api_client, "tasks", list(self.tasks))
        if not slug:
            return
        await self._load_tasks()
        if self.task_select:
            self.task_select.set_value(slug)

    async def _run(self) -> None:
        task = self.tasks.get(self.task_id or "")
        if task is None:
            return
        values = {k: str(v) for k, v in (self.form.values() if self.form else {}).items()}
        missing = missing_inputs(task, values)
        if missing:
            if self.error:
                self.error.set_text(f"Please fill in: {', '.join(missing)}")
            return
        if self.error:
            self.error.set_text("")
        await self.chat.run_task(task.task_id, values, run_label(task, values), agent_id=self.agent_id)

    async def _on_definitions_changed(self, data: Any) -> None:
        if not is_own_event(data, self._client) or data.get("kind") not in ("tasks", "agents"):
            return
        with self._client:
            if data.get("kind") == "agents":
                await self._load_agents()
                return
            if data.get("action") == "deleted" and data.get("name") == self.task_id:
                self.task_id = None
            await self._load_tasks()
            created = data.get("name") if data.get("action") == "created" else None
            if created in self.tasks and created != self.task_id:
                # e.g. a task taken over from the chat and saved: try it now
                await self._select_task(created)
            elif self.task_id is None and self.tasks:
                await self._select_task(next(iter(self.tasks)))
            else:
                self._build_form()
