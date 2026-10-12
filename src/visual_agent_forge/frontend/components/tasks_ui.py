"""
Visual Agent Forge - Tasks view
===============================
Trying and editing tasks. Run: choose a task and the agent that works on
it, fill in the task's inputs and run it — like a flow step: the task's
prompt with the inputs and its answer format (JSON with a schema is
enforced); follow-up questions are ordinary chat messages. Edit: the chat
talks to a builder agent (vaf_builder) that writes the task file. Each task
has one chat session for both (`task-<id>`), so the builder sees the runs;
the file is edited in the task inspector.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from nicegui import ui

from visual_agent_forge.frontend.components.builder import ModeBar
from visual_agent_forge.frontend.components.chat_ui import ChatUI
from visual_agent_forge.frontend.components.chat_ui.task_prompt import input_fields, missing_inputs
from visual_agent_forge.frontend.components.definition_files import (
    DEFINITIONS_CHANGED,
    IncludeBox,
    add_button,
    create_definition,
    definition_slug,
    definition_text,
    grouped_options,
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
        bar_state: dict[str, str] | None = None,
        on_bar_state: Callable[[dict[str, str]], None] | None = None,
        task_text: Callable[[str], str | None] | None = None,
    ):
        """`state` is {"task": id} and `bar_state` the Run/Edit mode with
        its agents, both remembered from last time. `task_text(id)` is the
        task file in the inspector (with unsaved edits), None if it shows
        something else."""
        state = state or {}
        self.api_client = api_client
        self.task_id: str | None = state.get("task")
        self.on_state_change = on_state_change
        self.tasks: dict[str, TaskSummary] = {}
        self.task_select: ui.select | None = None
        self.form_card: ui.card | None = None
        self.form_box: ui.column | None = None
        self.form: FormFields | None = None
        self.error: ui.label | None = None
        self.bar = ModeBar(api_client, state=bar_state, default_mode="run", run_default=DEFAULT_AGENT,
                           on_change=self._mode_changed, on_state=on_bar_state)
        self.task_text = task_text
        # Edit: the builder reviews or improves the file
        self.include = IncludeBox("Include task file", "task file", self._definition_file)
        self.chat = ChatUI(
            api_client=api_client, job_store=job_store, agent_id=self.bar.chat_agent or DEFAULT_AGENT,
            session_id=session_for(self.task_id), header=self._header, fixed=True,
            above_feed=self._form_area, task_button=False,
            input_addon=lambda: self.include.render(self.bar.editing), prepare_prompt=self.include.prepare,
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
        await self.bar.load()
        await self._load_tasks()
        if self.task_id not in self.tasks:
            self.task_id = next(iter(self.tasks), None)
        if self.task_select:
            self.task_select.set_value(self.task_id)
        self.chat.session_id = session_for(self.task_id)
        self._build_form()
        await self._mode_changed()
        await self.chat.initialize()
        self._open_inspector(keep_open=True)

    # --- top bar and form --------------------------------------------------

    def _header(self) -> None:
        self.bar.render_toggle()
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
        self.bar.render_select()

    async def _mode_changed(self) -> None:
        self.chat.agent_id = self.bar.chat_agent or DEFAULT_AGENT
        # Edit hides the form (like the Flows editor hides the run controls); the chat takes its room
        if self.form_card:
            self.form_card.set_visibility(not self.bar.editing)
        self.include.set_visible(self.bar.editing)

    def _form_area(self) -> None:
        # Not height-limited: the Run button must never slide under the chat
        with ui.card().classes("w-full p-3 gap-2 shadow-xs flex-none") as self.form_card:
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

    async def _load_tasks(self) -> None:
        tasks, err = await self.api_client.tasks.list()
        if err:
            ui.notify(f"⚠️ Tasks error: {err}", color="warning")
        self.tasks = {t.task_id: t for t in tasks or []}
        if self.task_select:
            self.task_select.set_options(
                grouped_options({t.task_id: t.name for t in self.tasks.values()},
                                {t.task_id: t.file_name for t in self.tasks.values()}),
                value=self.task_id if self.task_id in self.tasks else None,
            )

    def _remember(self) -> None:
        if self.on_state_change and self.task_id:
            self.on_state_change({"task": self.task_id})

    # --- actions -----------------------------------------------------------

    async def _select_task(self, task_id: str | None) -> None:
        if not task_id or task_id == self.task_id:
            return
        self.task_id = task_id
        if self.task_select and self.task_select.value != task_id:
            self.task_select.set_value(task_id)  # also when chosen by the view, e.g. a new task
        self._remember()
        self._build_form()
        await self.chat.switch_session(session_for(task_id))
        self._open_inspector(keep_open=True)

    async def _definition_file(self) -> tuple[str, str] | None:
        name = self.task_id
        text = await definition_text(self.api_client, "tasks", name, self.task_text) if name else None
        return (f"The current tasks/{name}.md", text) if text else None

    def _open_inspector(self, keep_open: bool = False) -> None:
        """The ◉ button toggles the inspector; choosing a task only opens it."""
        if self.task_id:
            bus.emit("open_inspector", {"mode": "task_config", "task_id": self.task_id, "keep_open": keep_open})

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
        # Every run from the same point; follow-up questions in the chat keep it
        await self.chat.run_task(task.task_id, values, run_label(task, values), agent_id=self.bar.run_agent, fresh=True)

    async def _on_definitions_changed(self, data: Any) -> None:
        if not is_own_event(data, self._client) or data.get("kind") not in ("tasks", "agents"):
            return
        with self._client:
            if data.get("kind") == "agents":
                await self.bar.load()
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
