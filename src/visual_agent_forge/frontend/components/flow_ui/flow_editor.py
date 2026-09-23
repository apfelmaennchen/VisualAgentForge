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

from visual_agent_forge.frontend.components.flow_ui.flow_editor_model import (
    STEP_FIELDS,
    STEP_TYPES,
    append_script,
    available_references,
    block_for_script,
    replace_block_code,
    script_blocks,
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
from visual_agent_forge.frontend.components.flow_ui.step_card import (
    TYPE_ICON,
    edit_pencil,
)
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
        self.dirty_badge: ui.label | None = None
        self.source_box: ui.column | None = None
        self.source_toggle: ui.button | None = None
        self.save_button: ui.button | None = None
        self.revert_button: ui.button | None = None
        self._source_visible = False
        self.problems_label: ui.label | None = None
        self._error_labels: dict[StepPath, ui.label] = {}
        self._header_errors: ui.label | None = None
        # block index -> code editors showing that block (node + scripts card)
        self._code_editors: dict[int, list[ui.codemirror]] = {}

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

    def render(self, toolbar: ui.row | None = None) -> None:
        """Renders the editor body; its controls go into `toolbar` (the second
        row of the flow view's top bar) so there is no extra toolbar line.
        Status on the left, actions on the right, Save as primary action."""
        with toolbar if toolbar is not None else ui.row().classes("w-full items-center gap-2"):
            self.dirty_badge = ui.label("").classes("text-xs font-semibold flex-none")
            self.problems_label = ui.label("").classes("text-xs truncate flex-1 min-w-0")
            self.source_toggle = ui.button(
                "Source", icon="code", on_click=self._toggle_source
            ).props("flat dense no-caps color=grey-8").classes("text-xs flex-none")
            self.source_toggle.tooltip(f"Show / hide the file flows/{self.flow.file_name}")
            self.revert_button = ui.button(
                "Revert", icon="undo", on_click=self.revert
            ).props("flat dense no-caps color=grey-8").classes("text-xs flex-none")
            self.save_button = ui.button(
                "Save flow", icon="save", on_click=self.save
            ).props("unelevated dense no-caps color=primary").classes("text-xs flex-none px-2")

        with ui.column().classes(
            "w-full h-[calc(100vh-190px)] gap-0 flex-col no-wrap border border-slate-200 "
            "rounded-lg bg-slate-50 overflow-hidden"
        ):
            with ui.scroll_area().classes("w-full flex-1 min-h-0"):
                self.cards_box = ui.column().classes("w-full gap-2 p-2 items-stretch")
            # The .md source is shown on demand (Source button)
            self.source_box = ui.column().classes(
                "w-full h-[40%] flex-none gap-0 border-t-2 border-slate-300 bg-white"
            )
            with self.source_box:
                self.source = ui.codemirror(
                    self.doc.text,
                    language="Markdown",
                    line_wrapping=False,
                    on_change=self._on_source_change,
                ).classes("w-full h-full")
            self.source_box.set_visibility(self._source_visible)

        ui.timer(0.4, self._apply_pending_source)
        self._rebuild_cards()
        self._update_toolbar()

    def _toggle_source(self) -> None:
        self._source_visible = not self._source_visible
        if self.source_box:
            self.source_box.set_visibility(self._source_visible)
        self._update_toolbar()

    def _rebuild_cards(self) -> None:
        if not self.cards_box:
            return
        self.cards_box.clear()
        self._error_labels = {}
        self._code_editors = {}
        with self.cards_box:
            self._render_header()
            steps = self.doc.get(["steps"]) or []
            self._render_step_list(steps if isinstance(steps, list) else [], ())
            self._render_scripts_card()
        self._show_errors()

    def _render_header(self) -> None:
        with ui.card().classes("w-full p-3 gap-2 shadow-xs"):
            with ui.row().classes("w-full gap-2 no-wrap"):
                self._text_field(["name"], "Flow name", classes="flex-1")
            self._text_field(["description"], "Description", classes="w-full")
            ui.checkbox(
                "Agents see the session history (earlier steps and runs in the same session)",
                value=bool(self.doc.get(["session_history"])),
                on_change=lambda e: self._set_structural(
                    ["session_history"], True if e.value else None
                ),
            ).props("dense").classes("text-xs")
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
                    up = ui.button(
                        icon="arrow_upward", on_click=lambda p=path: self._move_step(p, -1)
                    ).props("flat round dense size=sm").tooltip("Move up")
                    up.set_enabled(path[-1] > 0)
                    down = ui.button(
                        icon="arrow_downward", on_click=lambda p=path: self._move_step(p, 1)
                    ).props("flat round dense size=sm").tooltip("Move down")
                    down.set_enabled(path[-1] < siblings - 1)
                    ui.button(
                        icon="delete", on_click=lambda p=path: self._delete_step(p)
                    ).props("flat round dense size=sm color=negative").tooltip("Delete step")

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
                        field = self._step_field(step, base, key, label, widget, source)
                        if key == "__loop_target__" and field is not None:
                            self._reference_picker(field, path)
                    if step_type == "agent":
                        self._history_select(step, base)

                if step_type == "script":
                    self._render_script_code(step)

                self._render_inputs(step, base, step_type, path)

                self._error_labels[path] = ui.label("").classes(
                    "text-xs text-rose-600 whitespace-pre-line"
                )

                if step_type == "loop":
                    nested = step.get("steps")
                    with ui.column().classes("w-full gap-2 border-l-2 border-sky-200 pl-2"):
                        self._render_step_list(nested if isinstance(nested, list) else [], path)

    def _render_inputs(
        self, step: dict[str, Any], base: list, step_type: str, path: StepPath
    ) -> None:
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
                        value_field = self._text_field(base + [key, name], None, classes="flex-1")
                        self._reference_picker(value_field, path)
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
    ) -> ui.input | None:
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
            return self._text_field(path, label, classes="flex-1 min-w-[140px]")

        options = self._options(source)
        if value is not None and str(value) not in options:
            options = options + [str(value)]
        select = ui.select(
            options,
            value=None if value is None else str(value),
            label=label,
            with_input=True,
            # Agents/tasks only from the project's files (no typos); scripts
            # may also name a CLI command
            new_value_mode="add-unique" if source == "scripts" else None,
            on_change=lambda e, p=path, s=source: (
                self._set_structural(p, e.value) if s in ("agents", "tasks") else self._set(p, e.value)
            ),
        ).props("dense outlined options-dense").classes("min-w-[160px] flex-1 text-xs")
        if source in ("agents", "tasks"):
            with select.add_slot("append"):
                edit_pencil(source, lambda sel=select: sel.value)

    # --- inline scripts ----------------------------------------------------

    def _render_script_code(self, step: dict[str, Any]) -> None:
        name = str(step.get("script") or "")
        if not name or step.get("execution_mode") == "cli":
            return
        block = block_for_script(self.doc.body, name)
        if block is None:
            with ui.row().classes("w-full items-center gap-2"):
                ui.label(f"No inline function '{name}' in this flow.").classes(
                    "text-xs text-slate-500"
                )
                params = list((step.get(inputs_key(step)) or {}).keys())
                ui.button(
                    f"Create def {name}(...)",
                    icon="add",
                    on_click=lambda n=name, p=params: self._create_script(n, p),
                ).props("flat dense size=sm color=primary no-caps")
            return
        with ui.expansion(f"Code · {name}", icon="code", value=True).classes(
            "w-full bg-slate-50 border border-slate-200 rounded-md"
        ).props("dense"):
            self._code_editor(block.index, block.code, height="h-48")

    def _render_scripts_card(self) -> None:
        blocks = script_blocks(self.doc.body)
        with ui.expansion(
            f"Inline Python scripts ({len(blocks)})", icon="code", value=False
        ).classes("w-full border border-slate-200 rounded-lg bg-white shadow-xs text-xs"):
            with ui.column().classes("w-full gap-2 p-2"):
                ui.label(
                    "```python blocks in the flow's Markdown part. Every function can be "
                    "used as a script step; its arguments are the step's inputs."
                ).classes("text-xs text-slate-500")
                for block in blocks:
                    title = ", ".join(block.functions) or "(no functions)"
                    ui.label(title).classes("text-xs font-mono font-bold text-slate-700")
                    self._code_editor(block.index, block.code, height="h-40")
                ui.button(
                    "Add script function", icon="add", on_click=self._ask_new_script
                ).props("flat dense size=sm color=primary no-caps")

    def _code_editor(self, index: int, code: str, height: str) -> None:
        editor = ui.codemirror(
            code,
            language="Python",
            on_change=lambda e, i=index: self._on_code_change(i, e.value),
        ).classes(f"w-full {height} border border-slate-200 rounded")
        self._code_editors.setdefault(index, []).append(editor)

    def _on_code_change(self, index: int, code: str) -> None:
        if self._syncing or not self._can_edit():
            return
        if code == script_blocks(self.doc.body)[index].code:
            return
        self.doc.set_body(replace_block_code(self.doc.body, index, code))
        # Keep the other view of the same block (node / scripts card) in sync
        self._syncing = True
        try:
            for editor in self._code_editors.get(index, []):
                if editor.value != code:
                    editor.value = code
        finally:
            self._syncing = False
        self._changed(structural=False)

    def _create_script(self, name: str, params: list[str]) -> None:
        if not self._can_edit():
            return
        self.doc.set_body(append_script(self.doc.body, name, params))
        self._changed(structural=True)

    async def _ask_new_script(self) -> None:
        with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 min-w-[300px]"):
            ui.label("New script function").classes("text-sm font-bold")
            name = ui.input("Function name", placeholder="e.g. parse_invoice").props(
                "dense outlined autofocus"
            )
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Cancel", on_click=lambda: dialog.submit(None)).props("flat")
                ui.button("Create", on_click=lambda: dialog.submit(name.value)).props("color=primary")
        result = await dialog
        dialog.delete()
        result = (result or "").strip()
        if result and not result.isidentifier():
            ui.notify(f"'{result}' is not a valid Python function name.", color="warning")
        elif result:
            self._create_script(result, [])

    def _reference_picker(self, field: ui.input, path: StepPath) -> None:
        """Small menu next to a value field that inserts a valid reference
        (flow input, earlier step result, loop variable)."""
        references = available_references(self.doc, path)
        with ui.button(icon="data_object").props("flat round dense size=sm color=primary") as button:
            button.tooltip("Insert a reference")
            with ui.menu().props("dense"):
                if not references:
                    ui.menu_item("Nothing to reference yet").props("disable")
                for label, expression in references:
                    ui.menu_item(
                        f"{expression}  ·  {label}",
                        on_click=lambda _, f=field, e=expression: self._insert_reference(f, e),
                    ).classes("text-xs font-mono")

    @staticmethod
    def _insert_reference(field: ui.input, expression: str) -> None:
        current = (field.value or "").strip()
        # Setting the value triggers the field's normal change handling
        field.value = expression if not current else f"{current} {expression}"

    def _history_select(self, step: dict[str, Any], base: list) -> None:
        current = step.get("session_history")
        value = "inherit" if current is None else ("on" if current else "off")
        ui.select(
            {"inherit": "History: flow default", "on": "With session history", "off": "Isolated"},
            value=value,
            label="Chat history",
            on_change=lambda e, b=base: self._set_structural(
                b + ["session_history"], {"inherit": None, "on": True, "off": False}[e.value]
            ),
        ).props("dense outlined options-dense").classes("min-w-[170px] text-xs")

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
            self.dirty_badge.set_text("● Unsaved" if self.dirty else "Saved")
            self.dirty_badge.classes(
                replace="text-xs font-semibold flex-none "
                + ("text-amber-600" if self.dirty else "text-slate-400")
            )
        if self.save_button:
            self.save_button.set_enabled(self.dirty)
        if self.revert_button:
            self.revert_button.set_enabled(self.dirty)
        if self.source_toggle:
            self.source_toggle.props(
                f"color={'primary' if self._source_visible else 'grey-8'}"
            )
        if not self.problems_label:
            return
        base = "text-xs truncate flex-1 min-w-0 "
        if self._source_error:
            self.problems_label.set_text(f"Source: {self._source_error}")
            self.problems_label.classes(replace=base + "text-rose-600")
        elif self._report.count:
            self.problems_label.set_text(f"{self._report.count} problem(s) — see the marked cards")
            self.problems_label.classes(replace=base + "text-amber-700")
        else:
            self.problems_label.set_text("No problems")
            self.problems_label.classes(replace=base + "text-emerald-700")
