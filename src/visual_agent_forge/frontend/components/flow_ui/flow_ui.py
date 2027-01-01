"""
Visual Agent Forge - Flow Run View
==================================
Pick a flow, fill in its inputs, run it and watch it live: one card per step
with status, resolved inputs, results and the agent's live reasoning. Runs
can be paused, resumed, cancelled and restarted from any top-level step;
earlier runs of the flow can be re-opened from the run selector.

State lives in the process-wide FlowRunStore; this component only renders
it (updated from a UI timer, cards are changed in place).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

from nicegui import Client, background_tasks, ui

from visual_agent_forge.frontend.components.definition_files import (
    DEFINITIONS_CHANGED,
    builtin_badge,
    grouped_options,
    delete_definition,
    is_own_event,
)
from visual_agent_forge.frontend.components.definition_text import name_of, with_name
from visual_agent_forge.frontend.components import view_memory
from visual_agent_forge.frontend.components.event_bus import bus
from visual_agent_forge.frontend.components.flow_ui.flow_block_editor import BlockEditor
from visual_agent_forge.frontend.components.flow_ui.flow_editor import FlowEditor
from visual_agent_forge.frontend.components.flow_ui.file_field import FileSource
from visual_agent_forge.frontend.components.flow_ui.flow_inspector import FlowInspector
from visual_agent_forge.frontend.components.flow_ui.build_progress import BUILD_FLOW
from visual_agent_forge.frontend.components.flow_ui.flow_result import FlowResultView, show_record
from visual_agent_forge.frontend.components.flow_ui.flow_editor_model import (
    new_flow_text,
    slugify,
)
from visual_agent_forge.frontend.components.flow_ui.flow_run_store import (
    FlowRunStore,
    RunView,
)
from visual_agent_forge.frontend.components.flow_ui.step_card import FormFields, StepCard
from visual_agent_forge.frontend.components.flow_ui.trigger_panel import TriggerPanel
from visual_agent_forge.schemas.flow_runs import FlowRunStatus
from visual_agent_forge.schemas.flows import FlowInfo, FlowStep

_ITERATION_PATH = re.compile(r"^(?P<parent>.+)\[(?P<index>\d+)\]$")
_BRANCH_PATH = re.compile(r"^(?P<parent>.+)\.(?P<branch>then|else)$")
_INPUT_REF = re.compile(r"\binputs\.(\w+)")
_BARE_REF = re.compile(r"\{\{\s*(\w+)\s*[|}]")
_RESERVED_NAMES = {"steps", "inputs", "initial_inputs", "loop"}

NEW_SESSION = "__new__"
# A run someone is working on: a run a trigger starts does not replace it in the view
BUSY_STATUSES = (FlowRunStatus.RUNNING, FlowRunStatus.PAUSED, FlowRunStatus.AWAITING_INPUT)

RUN_STATUS_COLOR = {
    "running": "primary",
    "paused": "warning",
    "awaiting_input": "warning",
    "completed": "positive",
    "failed": "negative",
    "cancelled": "grey-7",
}


def guess_input_names(steps: list[FlowStep]) -> list[str]:
    """Collects flow input names referenced in step input templates
    (until flows declare their inputs explicitly, roadmap M2)."""
    names: list[str] = []
    local_vars: set[str] = set()

    def walk(step_list: list[FlowStep]) -> None:
        for step in step_list:
            if step.type.value == "loop":
                local_vars.add(step.item_var)
            texts = [json.dumps(step.inputs)]
            if isinstance(step.loop_over, str):
                texts.append(step.loop_over)
            for text in texts:
                for name in _INPUT_REF.findall(text) + _BARE_REF.findall(text):
                    if name not in names:
                        names.append(name)
            if step.steps:
                walk(step.steps)

    walk(steps)
    return [n for n in names if n not in _RESERVED_NAMES and n not in local_vars]


def inserted_steps(paths: list[str], steps: dict[str, Any]) -> set[str]:
    """Top-level steps of the flow as it is now that the run has not run,
    though it ran a later one: steps added to the flow file since. A
    restart can begin there (the run's earlier results stay); a step the
    run has not reached yet cannot, its predecessors have no results."""
    top = [p for p in paths if "." not in p and "[" not in p]
    out: set[str] = set()
    for i, path in enumerate(top):
        if path not in steps and any(later in steps for later in top[i + 1:]):
            out.add(path)
    return out


def awaiting_steps(run: Any) -> list[str]:
    """Paths of HITL steps that wait for an answer (not their containers)."""
    return [
        path for path, state in run.steps.items()
        if state.status.value == "awaiting_input" and state.step_type == "hitl"
    ]


def parse_input_value(raw: str) -> Any:
    text = raw.strip()
    if text[:1] in ("[", "{"):
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass
    return raw


class FlowUI:
    def __init__(
        self,
        api_client: Any,
        run_store: FlowRunStore,
        app_instance: Any = None,
        flow_id: str | None = None,
        execution_id: str | None = None,
        on_state_change: Callable[[dict[str, str]], None] | None = None,
        draft: str | None = None,
        builder_runs: dict[str, str] | None = None,
        on_builder_run: Callable[[dict[str, str]], None] | None = None,
        unsaved: dict[str, str] | None = None,
        on_unsaved: Callable[[dict[str, str]], None] | None = None,
        prefer_active: bool = False,
        show_triggers: bool = False,
    ):
        """`flow_id` / `execution_id` open that flow and run (from the
        dashboard, or the ones open last) instead of the first flow and its
        latest run. `on_state_change` is told the flow and run shown.
        `draft`: a flow file from a chat answer, opened in Edit unsaved.
        `builder_runs`: the builder panel's last run per flow, remembered
        across reloads (`on_builder_run` is told when it changes).
        `prefer_active`: `execution_id` is only the run open last, not one
        asked for: a newer run of the flow that runs or waits for a review
        is shown instead (a flow Trico started)."""
        self.api_client = api_client
        self.store = run_store
        self.app = app_instance

        self.flows: dict[str, FlowInfo] = {}
        self.flow_id: str | None = flow_id
        self._open_run: str | None = execution_id
        self._prefer_active = prefer_active
        self.on_state_change = on_state_change
        self._draft = draft
        # The builder panel beside the editor (flow Build a flow); its last run per flow
        self._builder: Any = None
        # Kept across reloads: a build runs for half an hour, and its result
        # should still land in this flow, not as a second one from the run view
        self._builder_runs: dict[str, str] = dict(builder_runs or {})
        self._on_builder_run = on_builder_run or (lambda runs: None)
        # Editor text not saved yet, per flow, kept across leaving the view
        # and reloads: a run starts the saved file, and a build taken over but
        # not saved ran the old flow for minutes unnoticed
        self._unsaved: dict[str, str] = dict(unsaved or {})
        self._on_unsaved = on_unsaved or (lambda texts: None)
        self.execution_id: str | None = None
        self.inputs: dict[str, str] = {}
        self.declared_inputs: list[dict[str, Any]] = []
        self.start_form: FormFields | None = None
        # Which flow the start form was drawn for and its fields' types: a
        # redraw of the same flow (after a save, "Save and run") keeps what
        # was typed
        self._start_form_flow: str | None = None
        self._start_form_kinds: dict[str, str] = {}
        self.triggers = TriggerPanel(api_client, on_run_started=self._show_triggered_run,
                                     on_triggered_run=self._follow_triggered_run)
        # Opened from the dashboard's list of triggers: their panel open
        self.triggers.open_first = show_triggers

        self._client: Client | None = None
        self._subscribed = False
        self._dirty = False
        self._last_version: int = -1
        self._cards: dict[str, StepCard] = {}
        self._last_status: FlowRunStatus | None = None
        self.mode = "run"  # "run" | "edit"
        self.session_choice = NEW_SESSION
        # The flow the session was chosen with: a session picked with another
        # flow's run belongs to that flow (runs would land in its work folder)
        self._session_flow: str | None = None
        self._run_sessions: dict[str, str] = {}  # execution_id -> session_id
        self._active_runs: list[str] = []  # running or waiting for a review, newest first
        self._run_order: list[str] = []  # newest first
        self._run_select_guard = False
        self.editor: FlowEditor | None = None
        # Blocks (sentences, pills, action library) or the cards with every field
        self.editor_style = view_memory.recall("flow_editor_style", "all") or "blocks"
        self._inspector: FlowInspector | None = None
        self.btn_result: ui.button | None = None
        # (run, status) whose result was shown last: shown once per finish
        self._result_key: tuple[str, FlowRunStatus] | None = None

        # UI references
        self.flow_select: ui.select | None = None
        self.run_select: ui.select | None = None
        self.step_mode: ui.checkbox | None = None
        self.btn_run: ui.button | None = None
        self.btn_pause: ui.button | None = None
        self.btn_stop: ui.button | None = None
        self.pause_tooltip: ui.tooltip | None = None
        self.header_box: ui.column | None = None
        self.inputs_box: ui.column | None = None
        self.steps_box: ui.column | None = None
        self.status_badge: ui.badge | None = None
        self.status_label: ui.label | None = None
        self.error_label: ui.label | None = None
        self.mode_toggle: ui.toggle | None = None
        self.session_select: ui.select | None = None
        self.run_box: ui.column | None = None
        self.edit_box: ui.column | None = None
        self.run_controls: ui.row | None = None
        self.edit_controls: ui.row | None = None

    # --- lifecycle ---------------------------------------------------------

    async def initialize(self) -> None:
        await self._refresh_sessions()
        await self.refresh_flows()
        draft, self._draft = self._draft, None
        if draft:
            await self.take_draft(draft)

    async def take_draft(self, text: str) -> None:
        """A flow file written in the chat: into the editor of the flow of
        its name, unsaved, so the user checks it and saves (or reverts). A
        new name gets the file a new flow gets (the editor edits files)."""
        name = name_of(text).strip() or "New flow"
        slug = slugify(name)
        if not slug:
            return
        if slug == BUILD_FLOW:
            slug = f"{slug}_copy"  # a draft never replaces the flow that builds flows
        if slug not in self.flows:
            _, err = await self.api_client.files.save_file_content("flows", f"{slug}.md", new_flow_text(name))
            if err:
                ui.notify(f"Could not create flow: {err}", color="negative")
                return
        self.flow_id = slug
        await self.refresh_flows()
        self.mode = "edit"
        if self.mode_toggle:
            self.mode_toggle.set_value("edit")
        await self._open_editor()
        self._apply_mode()
        self._open_flow_inspector()
        if self.editor:
            self.editor.apply_text_now(text)
            ui.notify(f"flows/{slug}.md taken over: not saved yet. Check it, then Save (or Revert).",
                      color="info")

    async def _refresh_sessions(self, select: str | None = None) -> None:
        """Offers the top-level sessions (loop iterations run in
        '<session>/<loop>_<i>' sub-sessions, those are not listed)."""
        if not self.session_select:
            return
        sessions, err = await self.api_client.sessions.fetch_available()
        if err:
            ui.notify(f"Sessions error: {err}", color="warning")
            sessions = []
        options = {NEW_SESSION: "New session per run"}
        options.update({s: s for s in sorted(sessions or []) if "/" not in s})
        wanted = select or self.session_choice
        if wanted not in options:
            options[wanted] = wanted  # e.g. a new named session not used yet
        self.session_select.set_options(options, value=wanted)
        self.session_choice = wanted
        self._session_flow = self.flow_id

    def _on_session_picked(self, e: Any) -> None:
        self.session_choice, self._session_flow = e.value or NEW_SESSION, self.flow_id

    async def _new_session(self) -> None:
        with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 min-w-[320px]"):
            ui.label("New session").classes("text-sm font-bold")
            ui.label(
                "Runs in the same session share it. With 'session history' enabled "
                "in the flow, agents see earlier runs of this session."
            ).classes("text-xs text-slate-500")
            name = ui.input("Session name", placeholder="e.g. invoices-2026-09").props(
                "dense outlined autofocus"
            )
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Cancel", on_click=lambda: dialog.submit(None)).props("flat")
                ui.button("Create", on_click=lambda: dialog.submit(name.value)).props("color=primary")
        session = await dialog
        dialog.delete()
        session = (session or "").strip().replace("/", "-")
        if session:
            await self._refresh_sessions(select=session)

    def dispose(self) -> None:
        self.triggers.stop()
        if self._subscribed:
            self.store.unsubscribe(self._on_store_update)
            bus.off(DEFINITIONS_CHANGED, self._on_definitions_changed)
            self._subscribed = False

    async def _on_definitions_changed(self, data: Any) -> None:
        """Agents/tasks created or deleted in this tab (chat, inspector)."""
        if is_own_event(data, self._client) and data["kind"] in ("agents", "tasks") and self.editor:
            await self.editor.reload_options()

    def _on_store_update(self, execution_id: str) -> None:
        if execution_id == self.execution_id:
            self._dirty = True

    # --- data loading ------------------------------------------------------

    async def refresh_flows(self) -> None:
        flows, err = await self.api_client.flows.list()
        if err:
            ui.notify(f"Flows error: {err}", color="warning")
            return
        self.flows = {f.id: f for f in flows or []}
        if self.flow_select:
            self.flow_select.set_options(self._flow_options())
        if self._open_run and self.flow_id not in self.flows:
            # A run of a flow file that was deleted or renamed since
            ui.notify(f"The flow '{self.flow_id}' of this run no longer exists.", color="warning")
            self._open_run = None
        elif self.flow_id and self.flow_id not in self.flows:
            self.flow_id = None  # the flow open last was deleted meanwhile
        if self.flow_id not in self.flows:
            self.flow_id = next(iter(self.flows), None)
        if self.flow_select:
            self.flow_select.set_value(self.flow_id)
        await self._load_flow()

    def _flow_options(self) -> dict[str, str]:
        """The flows by name, grouped by the sub-folder of flows/ they sit in."""
        return grouped_options({f.id: f.name for f in self.flows.values()},
                               {f.id: f.file_name for f in self.flows.values()}, first=BUILD_FLOW)

    async def _load_flow(self) -> None:
        if self._session_flow != self.flow_id:
            # Whatever opened this flow (the selector, a new flow, a flow
            # taken over from the builder): a run of it starts in a session of
            # its own, not in the one picked with the flow open before
            self.session_choice, self._session_flow = NEW_SESSION, self.flow_id
            await self._refresh_sessions(select=NEW_SESSION)
        self.execution_id = None
        self._result_key = None
        self._build_flow()
        info = self.flows.get(self.flow_id) if self.flow_id else None
        await self.triggers.load(self.flow_id, bool(info and info.config.triggers))
        wanted, self._open_run = self._open_run, None
        if wanted and not await self._run_exists(wanted):
            wanted = None  # e.g. the run open last was deleted meanwhile
        await self._refresh_runs(select_latest=wanted is None)
        if wanted and self._prefer_active:
            # The run open last may be an old one; a newer one that runs or
            # waits for a review is what the user came for
            newer = self._run_order[:self._run_order.index(wanted)] if wanted in self._run_order else []
            wanted = next((run for run in newer if run in self._active_runs), wanted)
        self._prefer_active = False
        if wanted:
            await self._select_run(wanted)
            session = self._run_sessions.get(wanted)
            if session:
                await self._refresh_sessions(select=session)
        if not self.execution_id:
            self._remember()  # a flow without runs yet
            self._show_flow_beside()

    async def _refresh_runs(self, select_latest: bool = False) -> None:
        if not self.flow_id or not self.run_select:
            return
        runs, err = await self.api_client.flows.list_runs(flow_id=self.flow_id, limit=30)
        if err:
            ui.notify(f"Runs error: {err}", color="warning")
            return
        options = {
            r.execution_id: f"{r.created_at.astimezone():%d.%m. %H:%M} · {r.status.value}"
            for r in runs or []
        }
        self._run_sessions = {r.execution_id: r.session_id for r in runs or []}
        self._run_order = [r.execution_id for r in runs or []]
        self._active_runs = [r.execution_id for r in runs or []
                             if r.status in (FlowRunStatus.RUNNING, FlowRunStatus.AWAITING_INPUT)]
        # Setting options/value programmatically makes the select report a
        # change; the guard keeps that echo from re-selecting runs
        # (which ended in a select/echo ping-pong after deleting a run).
        self._run_select_guard = True
        try:
            value = self.execution_id if self.execution_id in options else None
            self.run_select.set_options(options, value=value)
        finally:
            self._run_select_guard = False
        if select_latest and options:
            await self._select_run(next(iter(options)))
        self._update_controls()

    async def _show_triggered_run(self, execution_id: str) -> None:
        """A run a trigger started (a test fire, a click on its last fire)."""
        await self._refresh_runs()
        await self._select_run(execution_id)

    async def _follow_triggered_run(self, execution_id: str) -> None:
        """A run a trigger started on its own (a file, a mail, a schedule):
        shown, so its result appears without a refresh; unless the run shown
        still runs or waits for its review, which is not taken away."""
        view = self._view()
        if view and view.run.execution_id != execution_id and view.run.status in BUSY_STATUSES:
            await self._refresh_runs()
            ui.notify("A trigger started a new run; it is listed under Run.", color="info")
            return
        await self._show_triggered_run(execution_id)

    async def _run_exists(self, execution_id: str) -> bool:
        run, err = await self.api_client.flows.get_run(execution_id)
        return err is None and run is not None and run.flow_id == self.flow_id

    def _remember(self) -> None:
        if self.on_state_change and self.flow_id:
            state = {"flow_id": self.flow_id}
            if self.execution_id:
                state["execution_id"] = self.execution_id
            self.on_state_change(state)

    async def _select_run(self, execution_id: str | None) -> None:
        if execution_id == self.execution_id:
            return
        self.execution_id = execution_id
        self._remember()
        self._last_status = None
        # Coming back to a finished run shows its result again
        self._result_key = None
        if self.run_select and self.run_select.value != execution_id:
            self._run_select_guard = True
            try:
                self.run_select.set_value(execution_id)
            finally:
                self._run_select_guard = False

        self._build_steps()
        if execution_id:
            await self.store.attach(execution_id)
        self._dirty = True

    # --- actions -----------------------------------------------------------

    def _set_unsaved(self, flow_id: str, text: str | None) -> None:
        if text is None:
            if self._unsaved.pop(flow_id, None) is None:
                return
        else:
            self._unsaved[flow_id] = text
        self._on_unsaved(dict(self._unsaved))

    async def _unsaved_before_run(self) -> bool:
        """The flow has edits not saved: save them first, run the saved file,
        or stay. False: do not start."""
        text = self._unsaved.get(self.flow_id or "")
        info = self.flows.get(self.flow_id or "")
        if text is None or info is None:
            return True
        with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 max-w-[480px]"):
            ui.label(f"{info.file_name} has unsaved changes").classes("text-sm font-bold")
            ui.label("A run starts the saved file. The changes in the editor (a build taken over, an edit) "
                     "are not in it yet.").classes("text-xs text-slate-600")
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Cancel", on_click=lambda: dialog.submit("stay")).props("flat")
                ui.button("Run the saved file", on_click=lambda: dialog.submit("old")).props("flat")
                ui.button("Save and run", on_click=lambda: dialog.submit("save")).props("color=primary")
        choice = await dialog
        dialog.delete()
        if choice == "old":
            return True
        if choice != "save":
            return False
        if self.editor and self.editor.flow.id == info.id:
            await self.editor.save()
            return not self.editor.dirty  # YAML errors: the editor said why
        _, err = await self.api_client.files.save_file_content("flows", info.file_name, text)
        if err:
            ui.notify(f"Could not save {info.file_name}: {err}", color="negative")
            return False
        self._set_unsaved(info.id, None)
        ui.notify(f"Saved {info.file_name}", color="positive")
        await self._after_save()
        return True

    async def start_run(self, skip_checks: bool = False) -> None:
        if not self.flow_id:
            return
        if not skip_checks and not await self._unsaved_before_run():
            return
        if self.start_form is not None:
            # Declared inputs: the backend checks types, required fields and
            # applies defaults
            inputs = self.start_form.values()
        else:
            # Empty fields count as "not provided", so the check can flag them
            inputs = {
                k: parse_input_value(v)
                for k, v in self.inputs.items()
                if k.strip() and str(v).strip()
            }
        execution_id, err, problems = await self.store.start(
            self.flow_id,
            inputs,
            session_id=None if self.session_choice == NEW_SESSION else self.session_choice,
            auto_pause_after_step=bool(self.step_mode and self.step_mode.value),
            skip_checks=skip_checks,
        )
        if problems:
            if await self._confirm_run_despite(problems):
                await self.start_run(skip_checks=True)
            return
        if err:
            ui.notify(f"Could not start flow: {err}", color="negative")
            return
        self.execution_id = None  # force re-selection
        await self._refresh_runs()
        await self._select_run(execution_id)
        await self._note_triggers()

    async def _note_triggers(self) -> None:
        """A flow with triggers, started by hand: say that this was one run and
        the triggers act on their own (a tester thought Start switches them on)."""
        info = self.flows.get(self.flow_id or "")
        if not (info and info.config.triggers):
            return
        infos, err = await self.api_client.flows.triggers(self.flow_id)
        if err or not infos:
            return
        on = [i for i in infos if i.enabled]
        state = (f"{len(on)} of {len(infos)} on" if on else f"{len(infos)}, all off")
        ui.notify(f"This was one run. The flow's triggers ({state}) start it on their own while VAF runs, "
                  "without Start; switch them on or off in the Triggers panel above.",
                  type="info", timeout=9000, close_button=True)

    async def _confirm_run_despite(self, problems: list[Any]) -> bool:
        """Shows the problems that blocked the start; nothing ran yet."""
        with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 max-w-[560px]"):
            with ui.row().classes("items-center gap-2"):
                ui.icon("rule", color="negative").classes("text-2xl")
                ui.label("The flow was not started").classes("text-sm font-bold")
            ui.label(
                "The check found mapping problems that would make steps fail "
                "at runtime. Nothing was sent to the model yet."
            ).classes("text-xs text-slate-600")
            with ui.column().classes("w-full gap-1 max-h-72 overflow-y-auto"):
                for problem in problems:
                    where = f"{problem.step_id}: " if problem.step_id else ""
                    ui.label(f"• {where}{problem.message}").classes("text-xs text-rose-700")
            ui.label(
                "Fix them in the inputs above or in Edit mode."
            ).classes("text-xs text-slate-500")
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Run anyway", on_click=lambda: dialog.submit(True)).props(
                    "flat color=negative no-caps"
                )
                ui.button("OK", on_click=lambda: dialog.submit(False)).props("color=primary")
        result = await dialog
        dialog.delete()
        return bool(result)

    async def delete_run(self) -> None:
        view = self._view()
        if not self.execution_id:
            return
        if view and view.run.status is FlowRunStatus.RUNNING:
            ui.notify("Cancel the run before deleting it.", color="warning")
            return
        with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 max-w-[380px]"):
            ui.label("Delete this run from the history?").classes("text-sm font-bold")
            ui.label(
                "Only the run record is removed. The session with the agents' "
                "messages stays and can still be opened in the chat."
            ).classes("text-xs text-slate-500")
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Cancel", on_click=lambda: dialog.submit(False)).props("flat")
                ui.button("Delete", on_click=lambda: dialog.submit(True)).props("color=negative")
        confirmed = await dialog
        dialog.delete()
        if not confirmed:
            return
        _, err = await self.api_client.flows.delete_run(self.execution_id)
        if err:
            ui.notify(f"Could not delete run: {err}", color="negative")
            return
        self.execution_id = None
        self._build_steps()
        await self._refresh_runs(select_latest=True)
        self._dirty = True

    async def toggle_pause(self) -> None:
        view = self._view()
        if not view:
            return
        if view.run.status is FlowRunStatus.RUNNING:
            err = await self.store.pause(view.run.execution_id)
            if not err:
                ui.notify("Pausing after the current step…", color="info")
        else:
            err = await self.store.resume(view.run.execution_id)
        if err:
            ui.notify(err, color="negative")

    async def cancel_run(self) -> None:
        view = self._view()
        if view:
            err = await self.store.cancel(view.run.execution_id)
            if err:
                ui.notify(err, color="negative")

    async def decide_approval(
        self, job_id: str, approval_id: str, approved: bool, comment: str | None
    ) -> str | None:
        """Approves or rejects a tool call an agent step waits for."""
        return await self.api_client.jobs.decide_approval(job_id, approval_id, approved, comment)

    async def submit_input(self, path: str, values: dict[str, Any]) -> str | None:
        """Sends a HITL answer. Returns the error text (shown by the form)."""
        view = self._view()
        if not view:
            return "No run selected."
        err = await self.store.submit_input(view.run.execution_id, path, values)
        # Validation messages are meant for the user; the status code is noise
        return err.removesuffix(" (422)") if err else None

    async def restart_from(self, path: str) -> None:
        view = self._view()
        if not view:
            return
        # Restart for the top-level step owning this card
        step_id = path.split(".")[0].split("[")[0]
        err = await self.store.restart(view.run.execution_id, step_id)
        if err:
            ui.notify(err, color="negative")
            return
        self._build_steps()
        self._dirty = True

    # --- rendering ---------------------------------------------------------

    def _view(self) -> RunView | None:
        return self.store.get(self.execution_id) if self.execution_id else None

    def _build_flow(self) -> None:
        """Header, inputs and step cards for the selected flow definition."""
        info = self.flows.get(self.flow_id) if self.flow_id else None
        if self.header_box:
            self.header_box.clear()
            with self.header_box:
                if info is None:
                    ui.label("No flows found in this project's flows/ folder.").classes(
                        "text-xs text-slate-500 italic"
                    )
                else:
                    ui.label(info.name).classes("text-sm font-bold text-slate-800")
                    if info.config.description:
                        ui.label(info.config.description).classes("text-xs text-slate-600")
                    with ui.row().classes("items-center gap-2"):
                        ui.label(info.file_name).classes("text-[10px] font-mono text-slate-400")
                        if info.builtin:
                            builtin_badge(info.overridden, "flow")
                    if info.config.documentation:
                        with ui.expansion("Documentation", icon="menu_book").classes(
                            "w-full text-xs"
                        ).props("dense"):
                            ui.markdown(info.config.documentation).classes("text-sm")

        # Declared inputs: a typed start form; otherwise names guessed from
        # the steps in a free-form editor
        self.declared_inputs = [f.model_dump(mode="json") for f in info.config.inputs] if info else []
        if not self.declared_inputs:
            names = guess_input_names(info.config.steps) if info else []
            self.inputs = {name: self.inputs.get(name, "") for name in names}
        self._render_inputs()
        self._build_steps()

    def _render_inputs(self) -> None:
        if not self.inputs_box:
            return
        self.inputs_box.clear()
        if self.declared_inputs:
            kinds = {f["name"]: f.get("type", "text") for f in self.declared_inputs}
            typed: dict[str, Any] = {}
            if self.start_form is not None and self._start_form_flow == self.flow_id:
                # A field whose type changed starts from its default: a text
                # typed for it may not fit a number or a choice
                typed = {
                    name: value for name, value in self.start_form.values().items()
                    if kinds.get(name) == self._start_form_kinds.get(name)
                }
            with self.inputs_box:
                self.start_form = FormFields(
                    self.declared_inputs,
                    values=typed,
                    files=FileSource(self.api_client),
                )
            self._start_form_flow = self.flow_id
            self._start_form_kinds = kinds
            return
        self.start_form = None
        with self.inputs_box:
            for key in list(self.inputs):
                with ui.row().classes("w-full items-center gap-2 no-wrap"):
                    ui.input(value=key).props("dense outlined readonly").classes(
                        "w-1/3 text-xs font-mono"
                    )
                    ui.input(
                        value=self.inputs[key],
                        placeholder='text, or JSON like ["a", "b"]',
                        on_change=lambda e, k=key: self.inputs.__setitem__(k, e.value),
                    ).props("dense outlined").classes("flex-1 text-xs")
                    ui.button(
                        icon="delete", on_click=lambda k=key: self._remove_input(k)
                    ).props("flat round dense size=sm color=red").tooltip("Remove input")
            with ui.row().classes("w-full items-center gap-2 no-wrap"):
                new_key = ui.input(placeholder="new input name").props("dense outlined").classes(
                    "w-1/3 text-xs font-mono"
                )
                ui.button(
                    "Add input", icon="add", on_click=lambda: self._add_input(new_key.value)
                ).props("flat dense size=sm color=primary")

    def _add_input(self, name: str | None) -> None:
        name = (name or "").strip()
        if name and name not in self.inputs:
            self.inputs[name] = ""
            self._render_inputs()

    def _remove_input(self, name: str) -> None:
        self.inputs.pop(name, None)
        self._render_inputs()

    def _build_steps(self) -> None:
        """(Re)creates the top-level step cards from the flow definition."""
        self._cards = {}
        self._last_version = -1
        if not self.steps_box:
            return
        self.steps_box.clear()
        info = self.flows.get(self.flow_id) if self.flow_id else None
        if not info:
            return
        with self.steps_box:
            for index, step in enumerate(info.config.steps):
                self._cards[step.id] = StepCard(
                    title=f"{index + 1}. {step.name or step.id}",
                    path=step.id,
                    step_def=step,
                    step_type=step.type.value,
                    on_restart=self.restart_from,
                    on_submit=self.submit_input,
                    on_decide=self.decide_approval,
                    code=self._script_code(step),
                    files=self._run_files(),
                )

    def _run_files(self) -> FileSource:
        """A review step's file field uploads into the shown run's folder."""
        return FileSource(self.api_client, lambda: self._run_sessions.get(self.execution_id or ""))

    def _script_code(self, step: FlowStep | None) -> str | None:
        info = self.flows.get(self.flow_id) if self.flow_id else None
        if not info or not step or step.type.value != "script" or not step.script:
            return None
        return info.config.inline_scripts.get(step.script)

    def _card_for(self, path: str, step_type: str) -> StepCard | None:
        """Finds or lazily creates the card for a (possibly nested) step path,
        e.g. "loop[2].websearch" inside the loop card's iteration 3."""
        card = self._cards.get(path)
        if card is not None:
            return card

        if "." not in path:
            # Top-level step not in the current definition (file changed)
            if not self.steps_box:
                return None
            with self.steps_box:
                card = StepCard(title=path, path=path, step_def=None, step_type=step_type)
            self._cards[path] = card
            return card

        prefix, sub_id = path.rsplit(".", 1)
        if match := _ITERATION_PATH.match(prefix):
            parent = self._cards.get(match["parent"])
            if parent is None or not hasattr(parent, "iterations_box"):
                return None
            siblings = parent.step_def.steps if parent.step_def else None
            container = parent.iteration_container(int(match["index"]))
        elif match := _BRANCH_PATH.match(prefix):
            parent = self._cards.get(match["parent"])
            if parent is None or not hasattr(parent, "branches_box"):
                return None
            branch = match["branch"]
            parent_def = parent.step_def
            siblings = (
                (parent_def.then_steps if branch == "then" else parent_def.else_steps)
                if parent_def else None
            )
            container = parent.branch_container(branch)
        elif (parent := self._cards.get(prefix)) is not None and hasattr(parent, "subflow_box"):
            sub_flow = self.flows.get(parent.step_def.flow_ref) if parent.step_def else None
            siblings = sub_flow.config.steps if sub_flow else None
            container = parent.subflow_box
        else:
            return None

        sub_def = next((s for s in siblings or [] if s.id == sub_id), None)
        with container:
            card = StepCard(
                title=sub_def.name or sub_id if sub_def else sub_id,
                path=path,
                step_def=sub_def,
                step_type=step_type,
                on_submit=self.submit_input,
                on_decide=self.decide_approval,
                compact=True,
                code=self._script_code(sub_def),
                files=self._run_files(),
            )
        self._cards[path] = card
        return card

    def _tick(self) -> None:
        view = self._view()
        version = view.version if view else -1
        if not self._dirty and version == self._last_version:
            return
        self._dirty = False
        self._last_version = version
        self._sync(view)

    def _sync(self, view: RunView | None) -> None:
        run = view.run if view else None
        can_restart = bool(run and not (view and view.streaming) and run.status is not FlowRunStatus.RUNNING)

        if run:
            if not self.inputs and run.inputs:
                self.inputs = {k: v if isinstance(v, str) else json.dumps(v) for k, v in run.inputs.items()}
                self._render_inputs()
            for path, state in run.steps.items():
                card = self._card_for(path, state.step_type)
                if card:
                    card.update(state, view.live_steps.get(path), can_restart)
            passed = inserted_steps(list(self._cards), run.steps)
            for path, card in self._cards.items():
                if path not in run.steps:
                    card.update(None, None, can_restart and path in passed)
        else:
            for card in self._cards.values():
                card.update(None, None, False)

        self._update_status(run)
        self._update_controls()

        status = run.status if run else None
        if status is FlowRunStatus.AWAITING_INPUT and self._last_status is FlowRunStatus.RUNNING:
            ui.notify("The flow is waiting for your input.", color="warning", icon="front_hand")
            waiting = awaiting_steps(run)
            card = self._cards.get(waiting[0]) if waiting else None
            if card:
                # After the card has expanded (it re-renders in this tick)
                ui.timer(0.5, card.scroll_into_view, once=True)
        finished = status in (FlowRunStatus.COMPLETED, FlowRunStatus.FAILED)
        if self.btn_result:
            self.btn_result.set_visibility(finished)
        if finished and (self.execution_id, status) != self._result_key:
            self._result_key = (self.execution_id, status)
            self._show_result(auto=True)
        elif not finished and (run is not None or not self.execution_id):
            # No result for what is shown now (no run, or it has not ended):
            # the inspector shows the flow, not another run's result
            self._show_flow_beside(keep=self.execution_id)
        if status != self._last_status:
            # Keep the run selector labels ("… · completed") current
            if self._last_status is not None:
                background_tasks.create(self._refresh_runs())
            self._last_status = status

    def _update_status(self, run) -> None:
        if not self.status_badge or not self.status_label or not self.error_label:
            return
        if run is None:
            self.status_badge.set_text("no run")
            self.status_badge.props("color=grey-6")
            self.status_label.set_text("Fill in the inputs and press play to start a run.")
            self.error_label.set_text("")
            return
        status = run.status.value
        self.status_badge.set_text(status)
        self.status_badge.props(f"color={RUN_STATUS_COLOR.get(status, 'grey-6')}")
        done = sum(1 for p, s in run.steps.items() if "." not in p and s.status.value == "completed")
        text = f"{done}/{run.total_steps} steps · session {run.session_id}"
        waiting = awaiting_steps(run)
        if waiting:
            text += f" · waiting for your input at {', '.join(waiting)}"
        self.status_label.set_text(text)
        self.error_label.set_text(run.error or "")

    def _update_controls(self) -> None:
        view = self._view()
        status = view.run.status if view else None
        running = status is FlowRunStatus.RUNNING
        if self.btn_run:
            self.btn_run.set_enabled(bool(self.flow_id) and not running)
        if self.btn_pause:
            resumable = bool(status and status.can_resume)
            self.btn_pause.set_enabled(running or resumable)
            self.btn_pause.props(f"icon={'pause' if running else 'play_circle'}")
            if self.pause_tooltip:
                self.pause_tooltip.set_text(
                    "Pause after the step running now (also inside a loop)" if running else "Resume run"
                )
        if self.btn_stop:
            self.btn_stop.set_enabled(
                status in (
                    FlowRunStatus.RUNNING,
                    FlowRunStatus.PAUSED,
                    FlowRunStatus.FAILED,
                    FlowRunStatus.AWAITING_INPUT,
                )
            )

    async def _on_flow_changed(self, e: Any) -> None:
        if not e.value or e.value == self.flow_id:
            return
        if not await self._confirm_discard():
            self.flow_select.set_value(self.flow_id)
            return
        self.flow_id = e.value
        self.inputs = {}
        await self._load_flow()
        if self.mode == "edit":
            await self._open_editor()

    # --- edit mode ---------------------------------------------------------

    async def _confirm_discard(self) -> bool:
        """Leaving an editor with unsaved changes: save them (the usual wish:
        after Take over all the flow looked done, and a run without saving
        ran the old file), discard them, or stay."""
        if not (self.editor and self.editor.dirty):
            return True
        with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 max-w-[460px]"):
            ui.label(f"{self.editor.flow.file_name} has unsaved changes").classes("text-sm font-bold")
            ui.label("A run starts the saved file: without saving, it runs the flow as it was.").classes(
                "text-xs text-slate-600")
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Keep editing", on_click=lambda: dialog.submit("stay")).props("flat")
                ui.button("Discard", on_click=lambda: dialog.submit("discard")).props("flat color=negative")
                ui.button("Save", on_click=lambda: dialog.submit("save")).props("color=primary")
        choice = await dialog
        dialog.delete()
        if choice == "save":
            await self.editor.save()
            if self.editor.dirty:  # not saved (YAML errors): the editor said why
                return False
            self.editor = None
            return True
        if choice == "discard":
            self._set_unsaved(self.editor.flow.id, None)
            self.editor = None
            return True
        return False

    async def _on_mode_changed(self, e: Any) -> None:
        if e.value == self.mode:
            return
        if e.value == "run" and not await self._confirm_discard():
            self.mode_toggle.set_value("edit")
            return
        self.mode = e.value
        if self.mode == "edit":
            await self._open_editor()
        self._apply_mode()

    def _apply_mode(self) -> None:
        editing = self.mode == "edit"
        for element, visible in (
            (self.run_box, not editing),
            (self.run_controls, not editing),
            (self.edit_box, editing),
            (self.edit_controls, editing),
        ):
            if element:
                element.set_visibility(visible)

    async def _open_editor(self) -> None:
        if not self.edit_box:
            return
        # Another flow (or the same anew): its own builder panel
        self._dispose_builder()
        self.edit_box.clear()
        if self.edit_controls:
            self.edit_controls.clear()
        info = self.flows.get(self.flow_id) if self.flow_id else None
        if info is None:
            with self.edit_box:
                ui.label("No flow selected.").classes("text-xs text-slate-500 italic")
            return
        editor_class = BlockEditor if self.editor_style == "blocks" else FlowEditor
        self.editor = editor_class(self.api_client, info, on_saved=self._after_save)
        self.editor.on_text_changed = self._editor_text_changed
        self.editor.on_dirty = lambda text, fid=info.id: self._set_unsaved(fid, text)
        err = await self.editor.load()
        with self.edit_box:
            if err:
                ui.label(f"Cannot edit {info.file_name}: {err}").classes("text-xs text-rose-600")
                return
            self.editor.render(toolbar=self.edit_controls)
        restored = self._unsaved.get(info.id)
        if restored is not None and not err and restored != self.editor.doc.text:
            # Left or reloaded with unsaved changes: they come back, unsaved
            self.editor.apply_text_now(restored)
            ui.notify(f"Unsaved changes to {info.file_name} restored: check them, then Save (or Revert).",
                      color="warning", multi_line=True)
        if self.edit_controls:
            with self.edit_controls:
                ui.button("Builder", icon="auto_awesome", on_click=self._open_builder).props(
                    "dense flat no-caps color=primary").classes("flex-none text-xs").tooltip(
                    "Describe the flow: Build a flow drafts, checks and corrects it, then it goes into "
                    "the blocks (in the inspector)")
                ui.toggle({"blocks": "Blocks", "cards": "Cards"}, value=self.editor_style,
                          on_change=lambda e: self._switch_editor_style(e.value)).props(
                    "dense no-caps size=sm toggle-color=primary").classes("flex-none").tooltip(
                    "Blocks: steps as sentences, references as pills, an action library · "
                    "Cards: every field of every step")

    # --- builder panel (block editor) ------------------------------------------

    def _open_builder(self) -> None:
        bus.emit("open_inspector", {"mode": "flow_builder", "flow_id": self.flow_id, "controller": self})

    async def render_builder(self, container: Any) -> None:
        """Called by the page's inspector handler for mode "flow_builder": the
        flow Build a flow beside the blocks (see flow_builder_panel)."""
        from visual_agent_forge.frontend.components.flow_ui.flow_builder_panel import BuilderPanel

        self._dispose_builder()
        self._builder = BuilderPanel(self.api_client, self.flow_id or "new", self._flow_for_builder,
                                     self._take_from_builder, self._builder_runs, self._name_for_builder,
                                     on_run=lambda: self._on_builder_run(dict(self._builder_runs)))
        await self._builder.render(container, on_close=lambda: container.set_visibility(False),
                                   on_file=self._open_flow_inspector)

    def _dispose_builder(self) -> None:
        if self._builder is not None:
            self._builder.dispose()
            self._builder = None

    def _flow_for_builder(self) -> str:
        """The flow as the blocks show it (unsaved changes too), when it has
        steps: the builder changes what you see. Empty for a new flow, and
        beside Build a flow itself: from there it builds a new one."""
        if not self.editor or not self.editor.doc.get(["steps"]) or self.flow_id == BUILD_FLOW:
            return ""
        return self.editor.doc.text

    def _name_for_builder(self) -> str:
        """The name a new, empty flow was given: the builder writes it, so
        its flow is this one and not a second flow of the builder's naming."""
        if not self.editor or self.editor.doc.get(["steps"]) or self.flow_id == BUILD_FLOW:
            return ""
        return name_of(self.editor.doc.text).strip()

    async def _take_from_builder(self, text: str) -> None:
        if not self.editor or self.flow_id == BUILD_FLOW:
            # Never into Build a flow itself: a flow built beside it is a new one
            await self.take_draft(text)
            return
        if name := self._name_for_builder():
            # A model may still name it its own way: the open flow keeps its name
            text = with_name(text, name)
        # Into the open flow (unsaved), whatever name the builder gave it
        self.editor.apply_text_now(text)
        ui.notify("The builder's flow is in the blocks, not saved yet: check it, then Save (or Revert).",
                  color="info")

    async def _switch_editor_style(self, style: str) -> None:
        """Same flow, other editor; unsaved changes come along."""
        if style == self.editor_style:
            return
        text, dirty = (self.editor.doc.text, self.editor.dirty) if self.editor else (None, False)
        self.editor_style = style
        view_memory.remember("flow_editor_style", "all", style)
        await self._open_editor()
        if dirty and text is not None and self.editor:
            self.editor.apply_text_now(text)

    # --- run result (right panel) ---------------------------------------------

    def _show_result(self, auto: bool) -> None:
        if not self.execution_id:
            return
        if self.btn_result:
            self.btn_result.props("color=primary").classes(remove="animate-pulse")
        bus.emit("open_inspector", {
            "mode": "flow_result",
            "execution_id": self.execution_id,
            "controller": self,
            "auto": auto,
            "on_skipped": self._result_waiting,
        })

    def _result_waiting(self) -> None:
        """The inspector shows a file the user opened: point to the result
        instead of replacing it."""
        if self.btn_result:
            self.btn_result.props("color=warning").classes(add="animate-pulse")

    async def render_result(self, container: ui.column) -> None:
        """Called by the page's inspector handler for mode "flow_result"."""
        view = self._view()
        if view is None:
            return
        run = view.run
        info = self.flows.get(run.flow_id)
        retry = self.toggle_pause if run.status.can_resume else None
        result = FlowResultView(container, run, info.name if info else run.flow_id,
                                on_open_session=self._open_session, on_retry=retry,
                                on_record=lambda: self._show_record(run.execution_id),
                                api_client=self.api_client)
        await result.show_documents(self.api_client, run)

    async def _show_record(self, execution_id: str) -> None:
        record, err = await self.api_client.flows.run_record(execution_id)
        if err or record is None:
            ui.notify(f"No run record: {err}", color="negative")
            return
        show_record(record.markdown, record.path)

    async def _open_session(self, session_id: str) -> None:
        bus.emit("switch_view", {"view": "workbench", "session_id": session_id})

    # --- flow inspector (right panel) -----------------------------------------

    def _show_flow_beside(self, keep: str | None = None) -> None:
        """Beside a flow without a result to show: the flow itself (what it
        does, its inputs), unless the user opened something there."""
        bus.emit("close_flow_result", {"keep": keep, "flow_id": self.flow_id, "controller": self})

    def _open_flow_inspector(self) -> None:
        if self.flow_id:
            bus.emit(
                "open_inspector",
                {"mode": "flow_config", "flow_id": self.flow_id, "controller": self},
            )

    def _editing(self, flow_id: str) -> bool:
        return bool(self.mode == "edit" and self.editor and self.editor.flow.id == flow_id)

    async def render_inspector(self, container: ui.column, card_cls: Any) -> None:
        """Called by the page's inspector handler for mode "flow_config"."""
        info = self.flows.get(self.flow_id) if self.flow_id else None
        if info is None:
            return
        linked = self._editing(info.id)
        if linked:
            text = self.editor.doc.text
        else:
            text, err = await self.api_client.files.download_as_text("flows", info.file_name)
            if err:
                ui.notify(f"Cannot open {info.file_name}: {err}", color="negative")
                return
        self._inspector = FlowInspector(
            container,
            card_cls,
            info.file_name,
            text or "",
            on_change=lambda t, fid=info.id: self._inspector_changed(fid, t),
            on_save=lambda t, fid=info.id, name=info.file_name: self._inspector_save(fid, name, t),
            linked_to_editor=linked,
            on_delete=lambda fid=info.id, name=info.file_name: self._delete_flow(fid, name),
        )

    async def _delete_flow(self, flow_id: str, file_name: str) -> None:
        view = self._view()
        if flow_id == self.flow_id and view and view.run.status is FlowRunStatus.RUNNING:
            ui.notify("Cancel the running run before deleting its flow.", color="warning")
            return
        # A built-in flow's copy: deleting it brings the built-in one back, which stays selected
        builtin = bool(self.flows.get(flow_id) and self.flows[flow_id].builtin)
        if not await delete_definition(self.api_client, "flows", file_name.removesuffix(".md")):
            return
        if self._inspector:
            self._inspector.container.clear()
            self._inspector.container.set_visibility(False)
            self._inspector = None
        if self.editor and self.editor.flow.id == flow_id:
            self.editor = None  # nothing left to save
        if self.flow_id == flow_id and not builtin:
            self.flow_id = None
        await self.refresh_flows()
        if self.mode == "edit":
            await self._open_editor()

    def _inspector_changed(self, flow_id: str, text: str) -> None:
        if self._editing(flow_id):
            self.editor.apply_text(text)

    async def _inspector_save(self, flow_id: str, file_name: str, text: str) -> None:
        if self._editing(flow_id):
            self.editor.apply_text_now(text)
            await self.editor.save()
            return
        _, err = await self.api_client.files.save_file_content("flows", file_name, text)
        if err:
            ui.notify(f"Could not save: {err}", color="negative")
            return
        self._set_unsaved(flow_id, None)  # the file saved here is newer than an old unsaved edit
        ui.notify(f"Saved {file_name}", color="positive")
        await self._after_save()

    def _editor_text_changed(self, text: str) -> None:
        inspector = self._inspector
        if (
            inspector and inspector.alive and self.editor
            and inspector.file_name == self.editor.flow.file_name
        ):
            inspector.set_text(text)

    async def _after_save(self) -> None:
        """The file changed: reload definitions so the run view uses them."""
        flows, err = await self.api_client.flows.list()
        if not err:
            self.flows = {f.id: f for f in flows or []}
            if self.flow_select:
                self.flow_select.set_options(self._flow_options())
                self.flow_select.set_value(self.flow_id)
            if self.editor and self.flow_id in self.flows:
                self.editor.flow = self.flows[self.flow_id]
            self._build_flow()
            # Triggers may have been added, renamed or removed
            info = self.flows.get(self.flow_id) if self.flow_id else None
            await self.triggers.load(self.flow_id, bool(info and info.config.triggers))
            self._dirty = True

    async def _on_refresh(self) -> None:
        if not await self._confirm_discard():
            return
        await self.refresh_flows()
        if self.mode == "edit":
            await self._open_editor()

    async def new_flow(self) -> None:
        if not await self._confirm_discard():
            return
        with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 min-w-[320px]"):
            ui.label("New flow").classes("text-sm font-bold")
            name = ui.input("Name", placeholder="e.g. Invoice processing").props("dense outlined autofocus")
            file_label = ui.label("").classes("text-[10px] font-mono text-slate-500")
            name.on_value_change(lambda e: file_label.set_text(f"flows/{slugify(e.value)}.md" if e.value else ""))
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Cancel", on_click=lambda: dialog.submit(None)).props("flat")
                ui.button("Create", on_click=lambda: dialog.submit(name.value)).props("color=primary")
        flow_name = await dialog
        dialog.delete()
        slug = slugify(flow_name or "")
        if not slug:
            return
        if slug in self.flows:
            ui.notify(f"A flow '{slug}' already exists.", color="warning")
            return
        _, err = await self.api_client.files.save_file_content(
            "flows", f"{slug}.md", new_flow_text(flow_name.strip())
        )
        if err:
            ui.notify(f"Could not create flow: {err}", color="negative")
            return
        self.flow_id = slug
        await self.refresh_flows()
        self.mode = "edit"
        self.mode_toggle.set_value("edit")
        await self._open_editor()
        self._apply_mode()
        # A new, empty flow: the builder beside it, to describe what it should do
        self._open_builder()

    async def _on_run_changed(self, e: Any) -> None:
        if self._run_select_guard:
            return
        if e.value is None or e.value not in (self.run_select.options or {}):
            # Stale value echoed by the browser (e.g. a just deleted run); the
            # selector cannot be cleared by the user. Show the actual run again.
            if self.execution_id in (self.run_select.options or {}):
                self._run_select_guard = True
                try:
                    self.run_select.set_value(self.execution_id)
                finally:
                    self._run_select_guard = False
            return
        if e.value != self.execution_id:
            self.inputs = {}
            await self._select_run(e.value)
            session = self._run_sessions.get(e.value or "")
            if session:
                # Picking a run on purpose: "run again" continues in its session
                await self._refresh_sessions(select=session)

    def render(self) -> None:
        self._client = ui.context.client
        if not self._subscribed:
            self.store.subscribe(self._on_store_update)
            bus.on(DEFINITIONS_CHANGED, self._on_definitions_changed)
            self._subscribed = True
            self._client.on_delete(self.dispose)

        ui.timer(0.2, self._tick)

        with ui.column().classes("w-full h-full p-0 gap-1.5 flex-col items-stretch"):
            self._render_top_bar()

            # --- RUN MODE ---
            self.run_box = ui.column().classes("w-full gap-1.5 p-0 items-stretch")
            with self.run_box:
                with ui.column().classes(
                    "w-full h-[calc(100vh-230px)] overflow-y-auto p-3 bg-slate-50 "
                    "border border-slate-200 rounded-lg gap-3 items-stretch"
                ):
                    with ui.card().classes("w-full p-3 gap-1 shadow-xs"):
                        self.header_box = ui.column().classes("w-full gap-1")
                    # Who starts it, what a run gets, what it does: the order of Edit mode
                    self.triggers.render()
                    with ui.expansion("INPUTS", icon="tune", value=True).classes(
                        "w-full border border-slate-200 rounded-lg bg-white text-xs font-bold "
                        "text-slate-700 shadow-xs"
                    ):
                        self.inputs_box = ui.column().classes("w-full gap-2 p-2 font-normal")
                    self.steps_box = ui.column().classes("w-full gap-2 items-stretch")

                with ui.row().classes(
                    "w-full items-center gap-2 bg-white p-2 border border-slate-300 rounded-lg "
                    "shadow-xs flex-none no-wrap"
                ):
                    self.status_badge = ui.badge("no run", color="grey-6")
                    self.status_label = ui.label("").classes("text-xs text-slate-600 truncate")
                    self.error_label = ui.label("").classes("text-xs text-rose-600 truncate flex-1")
                    self.btn_result = ui.button(
                        "Result", icon="task_alt", on_click=lambda: self._show_result(auto=False)
                    ).props("dense flat no-caps color=primary").classes("flex-none").tooltip(
                        "Show the run's result in the inspector"
                    )
                    self.btn_result.set_visibility(False)

            # --- EDIT MODE ---
            self.edit_box = ui.column().classes("w-full gap-1.5 p-0 items-stretch")

        self._apply_mode()
        self._update_controls()

    def _render_top_bar(self) -> None:
        # Grid: [mode toggle | flow field | reload]; the edit controls sit in
        # the flow field's column so "Save flow" lines up with it, the run
        # controls span the full width.
        with ui.grid(columns="auto minmax(0, 1fr) auto").classes(
            "w-full bg-slate-100 p-2 rounded-lg border border-slate-200 gap-2 shadow-xs "
            "flex-none items-center"
        ):
            self.mode_toggle = ui.toggle(
                {"run": "Run", "edit": "Edit"}, value=self.mode, on_change=self._on_mode_changed
            ).props("dense no-caps toggle-color=primary").classes("flex-none")

            self.flow_select = ui.select(
                options={}, label="Flow", on_change=self._on_flow_changed
            ).props("dense options-dense outlined bg-white").classes("flex-1 min-w-[140px]")
            with self.flow_select.add_slot("append"):
                ui.button(icon="preview").props(
                    "flat round dense color=primary size=sm"
                ).tooltip("Open the flow file in the inspector").on(
                    "click.stop", self._open_flow_inspector
                )
                ui.button(icon="add_circle", on_click=self.new_flow).props(
                    "flat round dense color=primary size=sm"
                ).tooltip("New flow").on("click.stop", lambda: None)

            ui.button(icon="refresh", on_click=self._on_refresh).props(
                "flat round dense color=grey-7"
            ).tooltip("Reload flows")

            # Second row: editor controls in edit mode (filled by FlowEditor)
            self.edit_controls = ui.row().classes(
                "col-start-2 col-span-2 w-full items-center gap-2 no-wrap"
            )
            self.run_controls = ui.row().classes("col-span-3 w-full items-center gap-2 no-wrap")
            with self.run_controls:
                self.session_select = ui.select(
                    options={NEW_SESSION: "New session per run"},
                    value=NEW_SESSION,
                    label="Session",
                    on_change=self._on_session_picked,
                ).props("dense options-dense outlined bg-white").classes("flex-1 min-w-[150px]")
                with self.session_select.add_slot("append"):
                    ui.button(icon="add_circle", on_click=self._new_session).props(
                        "flat round dense color=primary size=sm"
                    ).tooltip("New named session").on("click.stop", lambda: None)

                self.run_select = ui.select(
                    options={}, label="Run", on_change=self._on_run_changed
                ).props("dense options-dense outlined bg-white").classes(
                    "flex-1 min-w-[150px]"
                )
                with self.run_select.add_slot("append"):
                    ui.button(icon="delete", on_click=self.delete_run).props(
                        "flat round dense size=sm color=red"
                    ).tooltip("Delete this run from the history").on("click.stop", lambda: None)
                with ui.row().classes(
                    "items-center gap-0.5 bg-white border border-slate-300 rounded-md p-1 "
                    "shadow-xs flex-none"
                ):
                    self.btn_run = ui.button(icon="play_arrow", on_click=lambda: self.start_run()).props(
                        "flat round dense color=positive size=md"
                    ).tooltip("Start a new run")
                    self.btn_pause = ui.button(icon="pause", on_click=self.toggle_pause).props(
                        "flat round dense color=warning size=md"
                    )
                    with self.btn_pause:
                        self.pause_tooltip = ui.tooltip("Pause after the step running now (also inside a loop)")
                    self.btn_stop = ui.button(icon="stop", on_click=self.cancel_run).props(
                        "flat round dense color=negative size=md"
                    ).tooltip("Cancel run")
                # Two-line label left of the box to save width; clicking the
                # label toggles the box like a regular checkbox label
                with ui.row().classes("items-center gap-1 no-wrap flex-none"):
                    step_label = ui.label("Step\nmode").classes(
                        "text-[11px] text-slate-600 leading-tight text-left "
                        "whitespace-pre-line cursor-pointer select-none"
                    )
                    self.step_mode = ui.checkbox().props("dense").tooltip(
                        "Pause after every step"
                    )
                    step_label.on(
                        "click", lambda: self.step_mode.set_value(not self.step_mode.value)
                    )
