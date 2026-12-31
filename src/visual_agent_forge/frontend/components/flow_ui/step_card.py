"""
Visual Agent Forge - Flow Step Card
===================================
One card per flow step in the run view. Shows what the step is (type,
agent/task/script, input templates), its run state (status, duration,
attempt), resolved inputs, result or error, the live agent stream while an
agent step runs, for loops one nested section per iteration and for
conditions one per branch. A HITL step that waits shows its form.

Cards are updated in place (no rebuild per tick): the detail area is only
re-rendered when the step's status/attempt changes, the live stream is
appended incrementally.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any

from nicegui import ui

from visual_agent_forge.frontend.components.flow_ui import step_telemetry
from visual_agent_forge.frontend.components.open_links import render_open_links
from visual_agent_forge.frontend.components.flow_ui.checklist_field import ChecklistField
from visual_agent_forge.frontend.components.flow_ui.file_field import FileField, FileSource
from visual_agent_forge.frontend.components.flow_ui.readable import readable
from visual_agent_forge.frontend.components.event_bus import bus
from visual_agent_forge.frontend.components.approval_card import Decider
from visual_agent_forge.frontend.components.live_steps_view import LiveStepsView
from visual_agent_forge.schemas.flow_runs import StepRunState
from visual_agent_forge.schemas.flows import FlowStep
from visual_agent_forge.schemas.forms import form_default_text
from visual_agent_forge.schemas.models import is_cloud_model

MAX_VALUE_CHARS = 20_000

BASE_CLASSES = "w-full border rounded-lg shadow-xs text-xs text-slate-700"

STATUS_STYLE: dict[str, tuple[str, str]] = {
    # status: (card classes, badge color)
    "pending": ("border-slate-200 bg-white", "grey-6"),
    "running": ("border-sky-400 bg-sky-50/40 ring-1 ring-sky-300", "primary"),
    "completed": ("border-emerald-300 bg-emerald-50/30", "positive"),
    "failed": ("border-rose-300 bg-rose-50/40", "negative"),
    "cancelled": ("border-amber-300 bg-amber-50/30", "warning"),
    "awaiting_input": ("border-amber-400 bg-amber-50/60 ring-1 ring-amber-300", "warning"),
}

# Expanded automatically, so the user sees what happens (or what is asked)
AUTO_EXPAND = ("running", "failed", "awaiting_input")

TYPE_ICON = {
    "agent": "smart_toy",
    "script": "terminal",
    "tool": "build",
    "flow": "account_tree",
    "loop": "repeat",
    "condition": "call_split",
    "hitl": "front_hand",
    "decision": "rule",
}


INSPECTOR_MODES = {"agents": ("agent_config", "agent_id"), "tasks": ("task_config", "task_id")}


def open_in_inspector(kind: str, name: Any) -> None:
    """Opens agents/<name>.md or tasks/<name>.md in the right-side inspector."""
    if name:
        mode, key = INSPECTOR_MODES[kind]
        bus.emit("open_inspector", {"mode": mode, key: str(name)})


def edit_pencil(kind: str, get_name: Callable[[], Any]) -> ui.button:
    """The inspector button used in ChatUI's agent selector: small, inside the field.
    Put it into a select's "append" slot; click.stop keeps the dropdown closed."""
    return (
        ui.button(icon="preview")
        .props("flat round dense color=primary size=sm")
        .tooltip(f"Open {kind[:-1]} in the inspector")
        .on("click.stop", lambda: open_in_inspector(kind, get_name()))
    )


def format_value(value: Any) -> tuple[str, bool]:
    """Returns (text, is_markdown). Structured values become pretty JSON."""
    if isinstance(value, str):
        text, is_md = value, True
    else:
        try:
            text = json.dumps(value, indent=2, ensure_ascii=False, default=str)
        except Exception:
            text = str(value)
        is_md = False
    if len(text) > MAX_VALUE_CHARS:
        text = text[:MAX_VALUE_CHARS] + f"\n… ({len(text) - MAX_VALUE_CHARS} more characters)"
    return text, is_md


def render_value(label: str, value: Any, tone: str = "slate", readable_data: bool = False) -> None:
    """A value in a card; `readable_data` shows data as tables and fields
    (for a person to review) instead of JSON."""
    ui.label(label).classes("text-[10px] font-bold uppercase tracking-wider text-slate-500")
    text, is_md = (readable(value), True) if readable_data else format_value(value)
    if is_md:
        ui.markdown(text).classes(
            f"w-full text-sm text-slate-800 bg-white border border-{tone}-200 "
            "rounded-md p-2 break-words overflow-x-auto"
        )
    else:
        ui.code(text, language="json").classes("w-full text-xs max-h-96 overflow-auto")


class StepCard:
    def __init__(
        self,
        *,
        title: str,
        path: str,
        step_def: FlowStep | None,
        step_type: str,
        on_restart: Callable[[str], Awaitable[None]] | None = None,
        on_submit: Callable[[str, dict[str, Any]], Awaitable[str | None]] | None = None,
        on_decide: Decider | None = None,
        compact: bool = False,
        code: str | None = None,
        files: FileSource | None = None,
    ) -> None:
        self.path = path
        self._files = files
        self.step_def = step_def
        self.step_type = step_type
        self.compact = compact
        self._on_restart = on_restart
        self._on_submit = on_submit
        self._branches: dict[str, ui.column] = {}
        self._signature: tuple | None = None
        self._live_job_id: str | None = None
        self._iterations: dict[int, ui.column] = {}

        self.expansion = ui.expansion(value=False).classes(
            f"{BASE_CLASSES} {STATUS_STYLE['pending'][0]}"
        ).props("dense header-class='px-2 py-1'")

        with self.expansion.add_slot("header"):
            with ui.row().classes("w-full items-center gap-2 no-wrap min-w-0"):
                ui.icon(TYPE_ICON.get(step_type, "radio_button_unchecked")).classes(
                    "text-lg text-slate-500"
                )
                with ui.column().classes("gap-0 min-w-0 flex-1"):
                    ui.label(title).classes("w-full font-bold text-xs text-slate-800 truncate")
                    subtitle = self._subtitle()
                    if subtitle:
                        ui.label(subtitle).classes("w-full text-[10px] text-slate-500 font-mono truncate").tooltip(subtitle)
                self.spinner = ui.spinner(size="xs", color="primary")
                self.spinner.set_visibility(False)
                # shrink-0: a long subtitle is truncated, not drawn over these
                self.meta_label = ui.label("").classes("text-[10px] text-slate-500 font-mono shrink-0")
                self.status_badge = ui.badge("pending", color=STATUS_STYLE["pending"][1]).props(
                    "outline"
                ).classes("shrink-0")

        with self.expansion:
            with ui.column().classes("w-full gap-2 p-2 bg-white/70 border-t border-slate-200"):
                if not compact and step_def is not None:
                    self._render_definition()
                if code:
                    with ui.expansion("Script code", icon="code").classes(
                        "w-full text-xs bg-slate-50 border border-slate-200 rounded-md"
                    ).props("dense"):
                        ui.code(code, language="python").classes("w-full text-xs")
                if step_def is not None and step_def.type.value == "agent":
                    with ui.row().classes("w-full gap-3 items-center text-xs text-slate-600"):
                        for kind, name in (("agents", step_def.agent_id), ("tasks", step_def.task_id)):
                            with ui.row().classes("items-center gap-0 no-wrap"):
                                ui.label(f"{kind[:-1]}: {name}").classes("font-mono")
                                edit_pencil(kind, lambda n=name: n)
                self.details = ui.column().classes("w-full gap-2")
                self.live_container = ui.column().classes("w-full gap-1")
                self.live_view = LiveStepsView(self.live_container, on_decide)
                if step_type == "loop":
                    self.iterations_box = ui.column().classes("w-full gap-2")
                if step_type == "condition":
                    self.branches_box = ui.column().classes("w-full gap-2")
                if step_type == "flow":
                    # The sub-flow's steps ("<path>.<step id>"), created as they run
                    self.subflow_box = ui.column().classes("w-full gap-1 border-l-2 border-slate-300 pl-2")
                if on_restart is not None:
                    with ui.row().classes("w-full justify-end"):
                        self.restart_button = ui.button(
                            "Restart from here",
                            icon="replay",
                            on_click=lambda: self._on_restart(self.path),
                        ).props("flat dense size=sm color=primary")
                        self.restart_button.set_enabled(False)

    # --- static parts --------------------------------------------------------

    def _subtitle(self) -> str:
        d = self.step_def
        if d is None:
            return ""
        if d.type.value == "agent":
            return f"agent: {d.agent_id} · task: {d.task_id}"
        if d.type.value == "script":
            return f"script: {d.script} ({d.execution_mode})"
        if d.type.value == "tool":
            return f"tool: {d.tool}" + (" · approved in the flow" if d.approve else "")
        if d.type.value == "flow":
            return f"flow: {d.flow_ref}"
        if d.type.value == "loop":
            over = d.loop_over if isinstance(d.loop_over, str) else json.dumps(d.loop_over)
            text = f"over {over} as {d.item_var} · concurrency {d.concurrency}"
            if d.flow_ref and not d.steps:
                text += f" · flow {d.flow_ref}"
            return text + (f" · on error: {d.on_error}" if d.on_error != "fail" else "")
        if d.type.value == "condition":
            return f"if {d.condition}"
        if d.type.value == "decision":
            return f"decision · {', '.join(d.questions or {})}" + (f" · {d.model}" if d.model else "")
        if d.type.value == "hitl":
            fields = ", ".join(f.name for f in d.form or [])
            return f"human input · {fields}" if fields else "human confirmation"
        return d.type.value

    def _render_definition(self) -> None:
        if self.step_def and self.step_def.inputs:
            with ui.expansion("Input mapping", icon="alt_route").classes(
                "w-full text-xs bg-slate-50 border border-slate-200 rounded-md"
            ).props("dense"):
                ui.code(
                    json.dumps(self.step_def.inputs, indent=2, ensure_ascii=False),
                    language="json",
                ).classes("w-full text-xs")

    # --- dynamic parts -------------------------------------------------------

    def iteration_container(self, index: int) -> ui.column:
        box = self._iterations.get(index)
        if box is None:
            with self.iterations_box:
                box = ui.column().classes(
                    "w-full gap-1 border-l-2 border-slate-300 pl-2"
                )
                with box:
                    ui.label(f"Iteration {index + 1}").classes(
                        "text-[10px] font-bold uppercase tracking-wider text-slate-500"
                    )
            self._iterations[index] = box
        return box

    def scroll_into_view(self) -> None:
        ui.run_javascript(
            f"getHtmlElement({self.expansion.id})"
            "?.scrollIntoView({behavior: 'smooth', block: 'center'})"
        )

    def branch_container(self, branch: str) -> ui.column:
        box = self._branches.get(branch)
        if box is None:
            with self.branches_box:
                box = ui.column().classes("w-full gap-1 border-l-2 border-slate-300 pl-2")
                with box:
                    ui.label(f"{branch} branch").classes(
                        "text-[10px] font-bold uppercase tracking-wider text-slate-500"
                    )
            self._branches[branch] = box
        return box

    def update(
        self,
        state: StepRunState | None,
        live_steps: list[dict[str, Any]] | None,
        can_restart: bool,
    ) -> None:
        status = state.status.value if state else "pending"
        classes, color = STATUS_STYLE.get(status, STATUS_STYLE["pending"])

        signature = (
            status,
            state.attempt if state else 0,
            state.finished_at if state else None,
            state.job_id if state else None,
        )
        if signature != self._signature:
            self._signature = signature
            self.expansion.classes(replace=f"{BASE_CLASSES} {classes}")
            self.status_badge.set_text(status)
            self.status_badge.props(f"color={color}")
            self.spinner.set_visibility(status == "running")
            self.meta_label.set_text(self._meta_text(state))
            self._render_details(state)
            if status in AUTO_EXPAND:
                self.expansion.value = True

        if hasattr(self, "restart_button"):
            self.restart_button.set_enabled(can_restart and state is not None)

        # Live agent stream: reset per job (a retry is a new job)
        job_id = state.job_id if state else None
        if job_id != self._live_job_id:
            self.live_view.reset()
            self._live_job_id = job_id
        if live_steps:
            self.live_view.update(live_steps)
            if status != "running":
                self.live_view.finish()

    @staticmethod
    def _meta_text(state: StepRunState | None) -> str:
        if state is None:
            return ""
        parts = []
        if state.model:
            parts.append(f"☁ {state.model} (cloud)" if is_cloud_model(state.model) else state.model)
        if state.step_type == "condition" and state.inputs and "branch" in state.inputs:
            parts.append(f"→ {state.inputs['branch']}")
        if state.duration is not None:
            parts.append(f"{state.duration:.1f}s")
        if step_telemetry.short(state.telemetry):
            parts.append(step_telemetry.short(state.telemetry))
        if state.attempt > 1:
            parts.append(f"attempt {state.attempt}")
        return " · ".join(parts)

    def _render_details(self, state: StepRunState | None) -> None:
        self.details.clear()
        if state is None:
            return
        with self.details:
            if state.inputs:
                with ui.expansion("Resolved inputs", icon="input").classes(
                    "w-full text-xs bg-slate-50 border border-slate-200 rounded-md"
                ).props("dense"):
                    ui.code(
                        format_value(state.inputs)[0], language="json"
                    ).classes("w-full text-xs max-h-72 overflow-auto")
            if state.error:
                render_value("Error", state.error, tone="rose")
                render_open_links(state.error)
            if state.status.value == "awaiting_input" and self.step_type == "hitl" and state.request:
                HitlForm(state.path, state.request, self._on_submit, self._files)
            if state.status.value == "completed" and self.step_type not in ("loop", "condition"):
                label = "Answer" if self.step_type == "hitl" else "Result"
                render_value(label, state.result, tone="emerald")
            telemetry = step_telemetry.lines(state.telemetry)
            if telemetry:
                with ui.column().classes("w-full gap-0 bg-slate-50 border border-slate-200 rounded-md px-2 py-1"):
                    for line in telemetry:
                        ui.label(line).classes("text-[11px] text-slate-600")
            if state.job_id and self.step_type == "agent":
                ui.label(f"job {state.job_id} · session {state.session_id}").classes(
                    "text-[10px] font-mono text-slate-400"
                )


class FormFields:
    """Input widgets for form fields (FormField dicts): a HITL form or a
    flow's start form. values() returns the raw values; the backend checks
    and converts them (validate_form_values)."""

    def __init__(self, fields: list[dict[str, Any]], values: dict[str, Any] | None = None,
                 files: FileSource | None = None) -> None:
        self._fields: dict[str, tuple[str, Any]] = {}
        # Where a 'file' field uploads to and picks from; without it a file
        # field is a plain text field (a name in the workbench)
        self._files = files
        # A 'buttons' field: (name, options), drawn by the HITL form as its
        # send buttons instead of a widget here
        self.buttons: tuple[str, list[str]] | None = None
        for spec in fields:
            if spec.get("type") == "buttons" and self.buttons is None:
                self.buttons = (spec["name"], [str(o) for o in spec.get("options") or []])
                continue
            self._field(spec, (values or {}).get(spec["name"], spec.get("default")))

    def __bool__(self) -> bool:
        return bool(self._fields)

    def _field(self, spec: dict[str, Any], default: Any) -> None:
        name, kind = spec["name"], spec.get("type", "text")
        label = spec.get("label") or name
        if spec.get("required", True) and kind not in ("bool", "checklist"):
            label += " *"
        default = form_default_text(kind, default)

        element: Any
        if kind == "checklist":
            element = ChecklistField(label, spec.get("items"), default)
        elif kind == "bool":
            element = ui.checkbox(label, value=bool(default))
        elif kind == "choice":
            options = list(spec.get("options") or [])
            value = default if default in options else None
            if len(options) <= 4:
                ui.label(label).classes("text-xs text-slate-600 -mb-1")
                element = ui.toggle(options, value=value).props("dense no-caps outline color=grey-7 toggle-color=primary")
            else:
                element = ui.select(options, label=label, value=value).props("dense outlined")
        elif kind == "number":
            element = ui.number(label, value=default).props("dense outlined")
        elif kind == "file" and self._files is not None:
            element = FileField(label, str(default or ""), self._files)
        elif kind in ("textarea", "list"):
            element = ui.textarea(label, value=default or "").props("dense outlined autogrow")
            if kind == "list":
                element.props('placeholder="One item per line"')
        else:
            element = ui.input(label, value=default or "").props("dense outlined")
        if not isinstance(element, (FileField, ChecklistField)):
            element.classes("w-full" if kind not in ("bool", "choice") else "")
        if spec.get("description"):
            ui.label(spec["description"]).classes("text-[11px] text-slate-500 -mt-1")
        self._fields[name] = (kind, element)

    def values(self) -> dict[str, Any]:
        return {name: element.value for name, (_, element) in self._fields.items()}


class HitlForm:
    """What a waiting HITL step asks: message, the content to review and the
    form. Submitting sends the answer; the run then continues."""

    def __init__(
        self,
        path: str,
        request: dict[str, Any],
        on_submit: Callable[[str, dict[str, Any]], Awaitable[str | None]] | None,
        files: FileSource | None = None,
    ) -> None:
        self.path = path
        self._on_submit = on_submit

        with ui.column().classes(
            "w-full gap-2 p-3 bg-amber-50 border border-amber-300 rounded-md"
        ):
            with ui.row().classes("items-center gap-2"):
                ui.icon("front_hand").classes("text-amber-600 text-lg")
                ui.label("Your input is needed").classes("text-sm font-bold text-amber-800")
            if request.get("message"):
                ui.markdown(str(request["message"])).classes("w-full text-sm text-slate-800")
            if request.get("show") is not None:
                render_value("To review", request["show"], tone="amber", readable_data=True)
            self.form = FormFields(request.get("form") or [], files=files)
            self.buttons: list[Any] = []
            if self.form.buttons:
                # Each option is its own button: the click is the answer
                name, options = self.form.buttons
                with ui.row().classes("self-end gap-2"):
                    for index, option in enumerate(options):
                        self.buttons.append(ui.button(
                            option, on_click=lambda o=option: self._submit({name: o})
                        ).props(f"unelevated dense no-caps {'color=primary' if index == 0 else 'outline color=primary'}"
                                ).classes("px-3"))
            else:
                label = "Submit" if self.form else "Continue"
                self.buttons.append(ui.button(label, icon="send", on_click=lambda: self._submit({})).props(
                    "unelevated dense color=primary"
                ).classes("self-end px-3"))

    def values(self) -> dict[str, Any]:
        return self.form.values()

    async def _submit(self, extra: dict[str, Any]) -> None:
        if self._on_submit is None:
            return
        for button in self.buttons:
            button.disable()
        err = await self._on_submit(self.path, self.values() | extra)
        if err:
            ui.notify(err, color="negative", multi_line=True)
            for button in self.buttons:
                button.enable()
