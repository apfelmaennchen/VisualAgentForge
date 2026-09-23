"""
Visual Agent Forge - Flow Editor
================================
Hybrid editor for flows/*.md: cards for the flow header and every step on
top, the file's source below. Both views edit the same FrontmatterDocument,
so a change in a card shows up in the source immediately (only the touched
lines change, comments stay) and edits in the source rebuild the cards.

Steps can be added, removed and moved with buttons; agent and task fields
offer the project's agents/ and tasks/ files; problems are validated live
against the shared FlowConfig schema and shown on the affected card.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from nicegui import ui

from visual_agent_forge.frontend.components.event_bus import bus
from visual_agent_forge.frontend.components.flow_ui.flow_editor_model import (
    STEP_FIELDS,
    STEP_TYPES,
    StepPath,
    ValidationReport,
    all_step_ids,
    doc_path,
    inputs_key,
    list_path,
    loop_target_key,
    new_step,
    script_names,
    task_variables,
    validate_flow,
)
from visual_agent_forge.frontend.components.flow_ui.step_card import TYPE_ICON
from visual_agent_forge.frontend.components.frontmatter_document import (
    FrontmatterDocument,
    FrontmatterError,
)
from visual_agent_forge.schemas.flows import FlowInfo


class FlowEditor:
    def __init__(
        self,
        api_client: Any,
        flow: FlowInfo,
        on_saved: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self.api_client = api_client
        self.flow = flow
        self.on_saved = on_saved

        self.doc = FrontmatterDocument()
        self.dirty = False
        self.agents: list[str] = []
        self.tasks: list[str] = []
        self._task_vars: dict[str, list[str]] = {}
        self._report = ValidationReport()

        self._syncing = False  # True while we push text into the source view
        self._pending_source: str | None = None
        self._source_error: str | None = None
        self._open: dict[str, bool] = {}  # step id -> card expanded

        self.cards_box: ui.column | None = None
        self.source: ui.codemirror | None = None
        self.dirty_badge: ui.badge | None = None
        self.problems_label: ui.label | None = None
        self._error_labels: dict[StepPath, ui.label] = {}
        self._header_errors: ui.label | None = None

    # --- loading / saving ----------------------------------------------------

    async def load(self) -> str | None:
        text, err = await self.api_client.files.download_as_text("flows", self.flow.file_name)
        if err:
            return err
        try:
            self.doc.set_text(text or "")
        except FrontmatterError as exc:
            return str(exc)

        agents, _ = await self.api_client.agents.fetch_available()
        self.agents = [a.removesuffix(".md") for a in agents or []]
        tasks, _ = await self.api_client.files.list_files("tasks")
        self.tasks = [t.removesuffix(".md") for t in tasks or []]
        self.dirty = False
        self._validate()
        return None

    async def save(self) -> None:
        if self._source_error:
            ui.notify("The source has YAML errors, fix them before saving.", color="negative")
            return
        _, err = await self.api_client.files.save_file_content(
            "flows", self.flow.file_name, self.doc.text
        )
        if err:
            ui.notify(f"Could not save: {err}", color="negative")
            return
        self.dirty = False
        self._update_toolbar()
        problems = self._report.count
        ui.notify(
            f"Saved {self.flow.file_name}" + (f" with {problems} problem(s)" if problems else ""),
            color="warning" if problems else "positive",
        )
        if self.on_saved:
            await self.on_saved()

    async def revert(self) -> None:
        err = await self.load()
        if err:
            ui.notify(err, color="negative")
            return
        self._source_error = None
        self._push_source()
        self._rebuild_cards()
        self._update_toolbar()

    # --- rendering -----------------------------------------------------------

    def render(self) -> None:
        with ui.column().classes("w-full gap-1.5"):
            with ui.row().classes(
                "w-full items-center gap-2 bg-white border border-slate-200 rounded-lg p-2 no-wrap"
            ):
                ui.button("Save flow", icon="save", on_click=self.save).props(
                    "dense unelevated color=primary"
                ).classes("text-xs")
                ui.button("Revert", icon="undo", on_click=self.revert).props(
                    "dense flat color=grey-7"
                ).classes("text-xs")
                self.dirty_badge = ui.badge("unsaved", color="warning").props("outline")
                self.problems_label = ui.label("").classes("text-xs truncate flex-1")
                ui.label(self.flow.file_name).classes("text-[10px] font-mono text-slate-400")

            with ui.splitter(horizontal=True, value=62).classes(
                "w-full h-[calc(100vh-240px)] border border-slate-200 rounded-lg bg-slate-50"
            ) as splitter:
                with splitter.before:
                    self.cards_box = ui.column().classes("w-full gap-2 p-2 items-stretch")
                with splitter.after:
                    self.source = ui.codemirror(
                        self.doc.text,
                        language="Markdown",
                        line_wrapping=False,
                        on_change=self._on_source_change,
                    ).classes("w-full h-full")

        ui.timer(0.4, self._apply_pending_source)
        self._rebuild_cards()
        self._update_toolbar()

    def _rebuild_cards(self) -> None:
        if not self.cards_box:
            return
        self.cards_box.clear()
        self._error_labels = {}
        with self.cards_box:
            self._render_header()
            steps = self.doc.get(["steps"]) or []
            self._render_step_list(steps if isinstance(steps, list) else [], ())
        self._show_errors()

    def _render_header(self) -> None:
        with ui.card().classes("w-full p-3 gap-2 shadow-xs"):
            with ui.row().classes("w-full gap-2 no-wrap"):
                self._text_field(["name"], "Flow name", classes="flex-1")
            self._text_field(["description"], "Description", classes="w-full")
            self._header_errors = ui.label("").classes("text-xs text-rose-600 whitespace-pre-line")

    def _render_step_list(self, steps: list[Any], parent: StepPath) -> None:
        for index, step in enumerate(steps):
            if isinstance(step, dict):
                self._render_step_card(step, parent + (index,), len(steps))
        with ui.row().classes("w-full items-center gap-1"):
            label = "Add step" if not parent else "Add step to loop"
            ui.label(label).classes("text-[10px] uppercase font-bold text-slate-400 tracking-wider")
            for step_type in STEP_TYPES:
                ui.button(
                    step_type,
                    icon=TYPE_ICON.get(step_type),
                    on_click=lambda t=step_type, p=parent, n=len(steps): self._insert_step(p, n, t),
                ).props("flat dense size=sm color=primary no-caps")

    def _render_step_card(self, step: dict[str, Any], path: StepPath, siblings: int) -> None:
        step_type = str(step.get("type", ""))
        step_id = str(step.get("id", ""))
        base = doc_path(path)
        number = ".".join(str(i + 1) for i in path)

        expansion = ui.expansion(value=self._open.get(step_id, True)).classes(
            "w-full border border-slate-200 rounded-lg bg-white shadow-xs text-xs"
        ).props("dense header-class='px-2 py-1'")
        expansion.on_value_change(lambda e, sid=step_id: self._open.__setitem__(sid, e.value))

        with expansion.add_slot("header"):
            with ui.row().classes("w-full items-center gap-2 no-wrap min-w-0"):
                ui.icon(TYPE_ICON.get(step_type, "help_outline")).classes("text-lg text-slate-500")
                ui.label(f"{number}. {step.get('name') or step_id}").classes(
                    "font-bold text-xs text-slate-800 truncate flex-1"
                )
                ui.badge(step_type or "?", color="grey-6").props("outline")
                with ui.row().classes("gap-0 no-wrap").on("click.stop", lambda: None):
                    ui.button(
                        icon="arrow_upward", on_click=lambda p=path: self._move_step(p, -1)
                    ).props("flat round dense size=sm").set_enabled(path[-1] > 0)
                    ui.button(
                        icon="arrow_downward", on_click=lambda p=path: self._move_step(p, 1)
                    ).props("flat round dense size=sm").set_enabled(path[-1] < siblings - 1)
                    ui.button(
                        icon="delete", on_click=lambda p=path: self._delete_step(p)
                    ).props("flat round dense size=sm color=negative")

        with expansion:
            with ui.column().classes("w-full gap-2 p-2 border-t border-slate-100"):
                with ui.row().classes("w-full gap-2 no-wrap"):
                    self._text_field(base + ["id"], "Step id", classes="w-1/3", on_blur_only=True)
                    self._text_field(base + ["name"], "Display name", classes="flex-1")
                    ui.select(
                        STEP_TYPES if step_type in STEP_TYPES else STEP_TYPES + [step_type],
                        value=step_type or None,
                        label="Type",
                        on_change=lambda e, b=base: self._set_structural(b + ["type"], e.value),
                    ).props("dense outlined options-dense").classes("w-28")

                with ui.row().classes("w-full gap-2 items-center"):
                    for key, label, widget, source in STEP_FIELDS.get(step_type, []):
                        self._step_field(step, base, key, label, widget, source)
                    if step_type == "agent" and step.get("agent_id"):
                        ui.button(
                            icon="open_in_new",
                            on_click=lambda a=str(step["agent_id"]): bus.emit(
                                "open_inspector", {"mode": "agent_config", "agent_id": a}
                            ),
                        ).props("flat round dense size=sm color=primary").tooltip(
                            "Open agent in the inspector"
                        )

                self._render_inputs(step, base, step_type)

                self._error_labels[path] = ui.label("").classes(
                    "text-xs text-rose-600 whitespace-pre-line"
                )

                if step_type == "loop":
                    nested = step.get("steps")
                    with ui.column().classes("w-full gap-2 border-l-2 border-sky-200 pl-2"):
                        self._render_step_list(nested if isinstance(nested, list) else [], path)

    def _render_inputs(self, step: dict[str, Any], base: list, step_type: str) -> None:
        key = inputs_key(step)
        mapping = step.get(key)
        mapping = mapping if isinstance(mapping, dict) else {}
        with ui.expansion(f"Inputs ({len(mapping)})", icon="alt_route", value=bool(mapping)).classes(
            "w-full bg-slate-50 border border-slate-200 rounded-md"
        ).props("dense"):
            with ui.column().classes("w-full gap-1 p-1"):
                for name, value in mapping.items():
                    with ui.row().classes("w-full items-center gap-2 no-wrap"):
                        ui.input(value=str(name)).props("dense outlined").classes(
                            "w-1/3 font-mono text-xs"
                        ).on(
                            "blur",
                            lambda e, n=name, b=base, k=key: self._rename_input(b + [k, n], e),
                        )
                        self._text_field(base + [key, name], None, classes="flex-1")
                        ui.button(
                            icon="close",
                            on_click=lambda b=base, k=key, n=name: self._set_structural(b + [k, n], None),
                        ).props("flat round dense size=sm color=grey-6")
                with ui.row().classes("gap-1"):
                    ui.button(
                        "Add input", icon="add",
                        on_click=lambda b=base, k=key, m=mapping: self._add_input(b + [k], m),
                    ).props("flat dense size=sm color=primary no-caps")
                    if step_type == "agent" and step.get("task_id"):
                        ui.button(
                            "Add task variables", icon="playlist_add",
                            on_click=lambda b=base, k=key, t=str(step["task_id"]): self._add_task_variables(b + [k], t),
                        ).props("flat dense size=sm color=primary no-caps").tooltip(
                            "Adds an input for every input_variable of the task"
                        )

    # --- field widgets -------------------------------------------------------

    def _text_field(
        self, path: list, label: str | None, classes: str = "", on_blur_only: bool = False
    ) -> ui.input:
        value = self.doc.get(path)
        field = ui.input(label=label, value="" if value is None else str(value)).props(
            "dense outlined"
        ).classes(f"text-xs {classes}")
        if on_blur_only:
            # ids are references for other steps; only apply complete edits
            field.on("blur", lambda e, p=path, f=field: self._set_structural(p, f.value or None))
        else:
            field.on_value_change(lambda e, p=path: self._set(p, e.value))
        return field

    def _step_field(
        self, step: dict[str, Any], base: list, key: str, label: str, widget: str, source: Any
    ) -> None:
        if key == "__loop_target__":
            key = loop_target_key(step)
        path = base + [key]
        value = step.get(key)

        if widget == "number":
            ui.number(label, value=value, on_change=lambda e, p=path: self._set(
                p, None if e.value is None else int(e.value) if float(e.value).is_integer() else e.value
            )).props("dense outlined").classes("w-28 text-xs")
            return
        if widget == "text":
            self._text_field(path, label, classes="flex-1 min-w-[140px]")
            return

        options = self._options(source)
        if value is not None and str(value) not in options:
            options = options + [str(value)]
        ui.select(
            options,
            value=None if value is None else str(value),
            label=label,
            with_input=True,
            new_value_mode="add-unique" if isinstance(source, str) else None,
            on_change=lambda e, p=path, s=source: (
                self._set_structural(p, e.value) if s in ("agents", "tasks") else self._set(p, e.value)
            ),
        ).props("dense outlined options-dense").classes("min-w-[160px] flex-1 text-xs")

    def _options(self, source: Any) -> list[str]:
        if source == "agents":
            return list(self.agents)
        if source == "tasks":
            return list(self.tasks)
        if source == "scripts":
            return script_names(self.doc.body)
        return list(source or [])

    # --- document changes ----------------------------------------------------

    def _can_edit(self) -> bool:
        if self._source_error:
            ui.notify("Fix the YAML in the source first.", color="warning")
            return False
        return True

    def _set(self, path: list, value: Any) -> None:
        """Value change that does not affect the card structure."""
        if self._syncing or not self._can_edit():
            return
        if value in (None, "") and path[-1] not in ("name", "description") and not self._is_input(path):
            self.doc.delete(path)
        else:
            self.doc.set(path, "" if value is None else value)
        self._changed(structural=False)

    def _set_structural(self, path: list, value: Any) -> None:
        if not self._can_edit():
            return
        if value is None:
            self.doc.delete(path)
        else:
            self.doc.set(path, value)
        self._changed(structural=True)

    @staticmethod
    def _is_input(path: list) -> bool:
        return len(path) >= 2 and path[-2] in ("inputs", "task_inputs", "input_mapping")

    def _rename_input(self, path: list, event: Any) -> None:
        new_name = (event.sender.value or "").strip()
        if not new_name or new_name == path[-1] or not self._can_edit():
            return
        self.doc.rename_key(path, new_name)
        self._changed(structural=True)

    def _add_input(self, mapping_path: list, mapping: dict) -> None:
        if not self._can_edit():
            return
        number = 1
        while f"input_{number}" in mapping:
            number += 1
        self.doc.set(mapping_path + [f"input_{number}"], "")
        self._changed(structural=True)

    async def _add_task_variables(self, mapping_path: list, task_id: str) -> None:
        if not self._can_edit():
            return
        if task_id not in self._task_vars:
            text, err = await self.api_client.files.download_as_text("tasks", f"{task_id}.md")
            if err:
                ui.notify(f"Could not read task '{task_id}': {err}", color="warning")
                return
            self._task_vars[task_id] = task_variables(text or "")
        mapping = self.doc.get(mapping_path) or {}
        added = [v for v in self._task_vars[task_id] if v not in mapping]
        for variable in added:
            self.doc.set(mapping_path + [variable], f"{{{{ inputs.{variable} }}}}")
        if added:
            self._changed(structural=True)
        ui.notify(
            f"Added {', '.join(added)}" if added else "All task variables are already mapped",
            color="info",
        )

    def _insert_step(self, parent: StepPath, index: int, step_type: str) -> None:
        if not self._can_edit():
            return
        step = new_step(step_type, all_step_ids(self.doc), script_names(self.doc.body))
        self.doc.insert(list_path(parent + (index,)), index, step)
        self._open[step["id"]] = True
        self._changed(structural=True)

    def _move_step(self, path: StepPath, delta: int) -> None:
        if not self._can_edit():
            return
        self.doc.move(list_path(path), path[-1], path[-1] + delta)
        self._changed(structural=True)

    def _delete_step(self, path: StepPath) -> None:
        if not self._can_edit():
            return
        self.doc.remove(list_path(path), path[-1])
        self._changed(structural=True)

    def _changed(self, structural: bool) -> None:
        self.dirty = True
        self._push_source()
        self._validate()
        if structural:
            self._rebuild_cards()
        else:
            self._show_errors()
        self._update_toolbar()

    # --- source view ---------------------------------------------------------

    def _push_source(self) -> None:
        if self.source is None:
            return
        self._syncing = True
        try:
            self.source.value = self.doc.text
        finally:
            self._syncing = False

    def _on_source_change(self, e: Any) -> None:
        if self._syncing:
            return
        self._pending_source = e.value

    def _apply_pending_source(self) -> None:
        text, self._pending_source = self._pending_source, None
        if text is None or text == self.doc.text:
            return
        try:
            self.doc.set_text(text)
        except FrontmatterError as exc:
            self._source_error = str(exc)
            self._update_toolbar()
            return
        self._source_error = None
        self.dirty = True
        self._validate()
        self._rebuild_cards()
        self._update_toolbar()

    # --- validation / status -------------------------------------------------

    def _validate(self) -> None:
        self._report = validate_flow(
            self.doc, self.flow.id, agents=self.agents or None, tasks=self.tasks or None
        )

    def _show_errors(self) -> None:
        for path, label in self._error_labels.items():
            label.set_text("\n".join(self._report.steps.get(path, [])))
        if self._header_errors:
            self._header_errors.set_text("\n".join(self._report.header))

    def _update_toolbar(self) -> None:
        if self.dirty_badge:
            self.dirty_badge.set_visibility(self.dirty)
        if not self.problems_label:
            return
        if self._source_error:
            self.problems_label.set_text(f"Source: {self._source_error}")
            self.problems_label.classes(replace="text-xs truncate flex-1 text-rose-600")
        elif self._report.count:
            self.problems_label.set_text(f"{self._report.count} problem(s) — see the marked cards")
            self.problems_label.classes(replace="text-xs truncate flex-1 text-amber-700")
        else:
            self.problems_label.set_text("No problems")
            self.problems_label.classes(replace="text-xs truncate flex-1 text-emerald-700")
