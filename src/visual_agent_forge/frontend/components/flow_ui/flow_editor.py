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
    input_text,
    input_value,
    DECISION_FIELDS,
    DECISION_TYPES,
    FIELD_HINTS,
    FORM_FIELD_TYPES,
    HITL_FIELD_TYPES,
    criteria_text,
    new_question,
    parse_criteria,
    child_path,
    nested_lists,
    step_number,
    STEP_FIELDS,
    labelled_options,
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
    task_output_fields,
    task_variables,
    undeclared_input_refs,
    validate_flow,
)
from visual_agent_forge.frontend.components.definition_files import (
    add_button,
    create_definition,
    definition_path,
    grouped_options,
)
from visual_agent_forge.frontend.components.flow_ui import trigger_cards
from visual_agent_forge.frontend.components.flow_ui.trigger_editor_model import is_trigger_problem
from visual_agent_forge.frontend.components.flow_ui.step_card import (
    TYPE_ICON,
    edit_pencil,
    open_in_inspector,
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
        self.tasks: list[str] = []  # task ids (the file name; files may sit in sub-folders)
        self.task_labels: dict[str, str] = {}  # id -> 'folder › id' for the selectors
        # Other flows of the project (for flow steps): id -> declared input names
        self.flows: dict[str, list[str]] = {}
        # tool name -> ToolInfo (summary, parameters, approval)
        self.tools: dict[str, Any] = {}
        # Sub-folders of knowledge/ (for knowledge triggers)
        self.knowledge_folders: list[str] = []
        # trigger index -> (preview label, problems label, trigger id), see trigger_cards
        self._trigger_headers: dict[int, tuple[Any, Any, str]] = {}
        # task_id -> (input_variables, output_schema fields)
        self._task_info: dict[str, tuple[list[str], list[str]]] = {}
        # Consistency check by the backend (debounced after every change)
        self._server_problems: list[Any] = []
        self._check_pending = False
        self._report = ValidationReport()

        self._syncing = False  # True while we push text into the source view
        self._pending_source: str | None = None
        self._source_error: str | None = None
        self._open: dict[str, bool] = {}  # step id -> card expanded
        # Fields of the current cards by document path, and the one to focus
        # after the next rebuild: a rename rebuilds all cards, which would
        # otherwise drop the cursor the user just moved with TAB or ENTER
        self._fields: dict[tuple, ui.input] = {}
        self._refocus: tuple | None = None

        self.cards_box: ui.column | None = None
        self.dirty_badge: ui.label | None = None
        self.save_button: ui.button | None = None
        self.revert_button: ui.button | None = None
        self.problems_label: ui.label | None = None
        self._error_labels: dict[StepPath, ui.label] = {}
        self._header_errors: ui.label | None = None
        # block index -> code editors showing that block (node + scripts card)
        self._code_editors: dict[int, list[ui.codemirror]] = {}
        # Called with the full file text after every change made here; the
        # flow inspector (file view) listens to stay in sync
        self.on_text_changed: Callable[[str], None] | None = None
        # Called with the text while it differs from the file, with None once
        # saved or reverted: the flow view keeps it across leaving and reloads
        self.on_dirty: Callable[[str | None], None] | None = None

    # --- loading / saving ----------------------------------------------------

    async def load(self) -> str | None:
        text, err = await self.api_client.files.download_as_text("flows", self.flow.file_name)
        if err:
            return err
        try:
            self.doc.set_text(text or "")
        except FrontmatterError as exc:
            return str(exc)

        await self._fetch_options()
        for task_id in self._referenced_tasks():
            await self._task_details(task_id)
        self.dirty = False
        self._validate()
        return None

    async def _fetch_options(self) -> None:
        agents, _ = await self.api_client.agents.fetch_available()
        self.agents = [a.removesuffix(".md") for a in agents or []]
        # A task's id is its file name, also in a sub-folder: 'arbeitszeugnis/x.md' is task 'x'
        paths, _ = await self.api_client.files.definition_paths("tasks")
        if not paths:
            files, _ = await self.api_client.files.list_files("tasks")
            paths = {t.removesuffix(".md").rsplit("/", 1)[-1]: t for t in files or []}
        self.task_labels = grouped_options({task: task for task in paths}, paths)
        self.tasks = list(self.task_labels)
        tools, _ = await self.api_client.tools.fetch_infos()
        self.tools = {t.name: t for t in tools or []}
        flows, _ = await self.api_client.flows.list()
        self.flows = {
            f.id: [field.name for field in f.config.inputs] for f in flows or [] if f.id != self.flow.id
        }
        status, _ = await self.api_client.knowledge.status()
        self.knowledge_folders = list(status.folders) if status else []

    async def reload_options(self) -> None:
        """Agents or tasks were created/deleted: refresh the selectors."""
        before = (self.agents, self.tasks, self.flows)
        await self._fetch_options()
        # Replaced while the options loaded (another flow opened): nothing to draw
        if self.cards_box is not None and self.cards_box.is_deleted:
            return
        if (self.agents, self.tasks, self.flows) != before:
            self._rebuild_cards()

    def _referenced_tasks(self) -> list[str]:
        found: list[str] = []

        def walk(steps: Any) -> None:
            for step in steps or []:
                if isinstance(step, dict):
                    task_id = step.get("task_id")
                    if task_id and str(task_id) not in found:
                        found.append(str(task_id))
                    for _, nested in nested_lists(step):
                        walk(nested)

        walk(self.doc.get(["steps"]))
        return found

    async def _task_details(self, task_id: str) -> tuple[list[str], list[str]] | None:
        """input_variables and output fields of a task (cached)."""
        if task_id not in self._task_info:
            text, err = await self.api_client.files.download_as_text(
                "tasks", await definition_path(self.api_client, "tasks", task_id))
            if err:
                return None
            self._task_info[task_id] = (task_variables(text or ""), task_output_fields(text or ""))
        return self._task_info[task_id]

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
        self._report_dirty()
        self._update_toolbar()
        errors, _ = self._counts()
        ui.notify(
            f"Saved {self.flow.file_name}" + (f" with {errors} error(s)" if errors else ""),
            color="warning" if errors else "positive",
        )
        if self.on_saved:
            await self.on_saved()

    async def revert(self) -> None:
        err = await self.load()
        if err:
            ui.notify(err, color="negative")
            return
        self._report_dirty()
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
            # Same disk button as in the inspectors, without the text
            self.save_button = ui.button(icon="save", on_click=self.save).props(
                "dense flat color=primary"
            ).classes("flex-none").tooltip("Save flow")
            self.dirty_badge = ui.label("").classes("text-xs font-semibold flex-none")
            self.problems_label = ui.label("").classes("text-xs truncate min-w-0")
            self.revert_button = ui.button(
                "Revert", icon="undo", on_click=self.revert
            ).props("flat dense no-caps color=grey-8").classes("text-xs flex-none")

        self._render_body()

        ui.timer(0.4, self._apply_pending_source)
        ui.timer(0.8, self._run_server_check)
        self._check_pending = True
        self._rebuild_cards()
        self._update_toolbar()

    def _render_body(self) -> None:
        """The area the cards are rendered into (the block editor adds its library)."""
        with ui.column().classes(
            "w-full h-[calc(100vh-190px)] gap-0 flex-col no-wrap border border-slate-200 "
            "rounded-lg bg-slate-50 overflow-hidden"
        ):
            # Plain scrolling column: q-scroll-area would grow with long code
            # lines instead of letting the code editors scroll horizontally
            with ui.column().classes(
                "w-full flex-1 min-h-0 overflow-y-auto overflow-x-hidden gap-0"
            ):
                # The full file is edited in the flow inspector (right panel)
                self.cards_box = ui.column().classes("w-full min-w-0 gap-2 p-2 items-stretch")

    def _rebuild_cards(self) -> None:
        if not self.cards_box:
            return
        self.cards_box.clear()
        self._error_labels = {}
        self._code_editors = {}
        self._fields = {}
        with self.cards_box:
            self._render_header()
            steps = self.doc.get(["steps"]) or []
            self._render_step_list(steps if isinstance(steps, list) else [], ())
        self._show_errors()
        target, self._refocus = self._fields.get(self._refocus), None
        if target is not None:
            target.run_method("focus")

    def _render_header(self) -> None:
        with ui.card().classes("w-full p-3 gap-2 shadow-xs"):
            with ui.row().classes("w-full items-center gap-3 no-wrap"):
                name = self._text_field(["name"], "Flow name", classes="flex-1 min-w-0")
                name.tooltip(FIELD_HINTS["flow_name"])
                with name.add_slot("prepend"):
                    ui.icon("account_tree").classes("text-lg text-slate-500")
                ui.checkbox(
                    "Expose session history by default",
                    value=bool(self.doc.get(["session_history"])),
                    # Always written explicitly (true/false), never removed
                    on_change=lambda e: self._set_structural(["session_history"], bool(e.value)),
                ).props("dense").classes("text-xs flex-none").tooltip(FIELD_HINTS["session_history"])
            description = self._text_field(["description"], "Description", classes="w-full")
            self._render_flow_inputs()
            description.tooltip(FIELD_HINTS["flow_description"])
            with description.add_slot("prepend"):
                ui.icon("notes").classes("text-lg text-slate-500")
            output = self._text_field(["output"], "Result (output) — empty: the last step's result",
                                      classes="w-full")
            output.tooltip(FIELD_HINTS["flow_output"])
            with output.add_slot("prepend"):
                ui.icon("task_alt").classes("text-lg text-slate-500")
            trigger_cards.render(self)
            self._header_errors = ui.label("").classes("text-xs text-rose-600 whitespace-pre-line")

    def _render_step_list(self, steps: list[Any], parent: StepPath) -> None:
        for index, step in enumerate(steps):
            if isinstance(step, dict):
                self._render_step_card(step, parent + (index,), len(steps))
        # Looks like an empty, collapsed step card
        with ui.column().classes(
            "w-full items-center gap-0 px-2 py-1 border-2 border-dashed "
            "border-slate-300 rounded-lg bg-white/60 hover:border-sky-400 transition-colors"
        ):
            with ui.row().classes("items-center gap-1"):
                ui.icon("add_circle_outline").classes("text-lg text-slate-400")
                if not parent:
                    label = "Add step"
                elif isinstance(parent[-1], str):
                    label = f"Add step to the '{parent[-1]}' branch"
                else:
                    label = "Add step to loop"
                ui.label(label).classes("text-xs font-bold text-slate-500")
            with ui.row().classes("items-center justify-center gap-1"):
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
        number = step_number(path)

        expansion = ui.expansion(value=self._open.get(step_id, False)).classes(
            "w-full border border-slate-200 rounded-lg bg-white shadow-xs text-xs"
        ).props("dense header-class='px-2 py-1'")
        # The id is looked up when the card is toggled: it may have been renamed since
        expansion.on_value_change(
            lambda e, b=base: self._open.__setitem__(str(self.doc.get(b + ["id"])), e.value)
        )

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
                self._render_card_fields(step, path)

                for marker, nested in nested_lists(step):
                    if marker:
                        ui.label(f"{marker} ({'condition is true' if marker == 'then' else 'otherwise'})").classes(
                            "text-[10px] font-bold uppercase tracking-wider text-slate-500 mt-1"
                        )
                    with ui.column().classes("w-full gap-2 border-l-2 border-sky-200 pl-2"):
                        self._render_step_list(
                            nested if isinstance(nested, list) else [], child_path(path, marker)
                        )

    def _render_card_fields(self, step: dict[str, Any], path: StepPath, errors: bool = True) -> None:
        """Everything of a step but its nested steps: id, name, type, the
        fields of its type, form, questions, code, inputs (and its problems)."""
        step_type = str(step.get("type", ""))
        base = doc_path(path)
        with ui.row().classes("w-full gap-2 no-wrap"):
            self._text_field(
                base + ["id"], "Step id", classes="w-1/3", on_blur_only=True,
                tab_to=base + ["name"],
            ).tooltip(FIELD_HINTS["id"])
            self._text_field(base + ["name"], "Display name", classes="flex-1").tooltip(
                FIELD_HINTS["name"]
            )
            ui.select(
                STEP_TYPES if step_type in STEP_TYPES else STEP_TYPES + [step_type],
                value=step_type or None,
                label="Type",
                on_change=lambda e, b=base: self._set_structural(b + ["type"], e.value),
            ).props("dense outlined options-dense").classes("w-28").tooltip(FIELD_HINTS["type"])

        with ui.row().classes("w-full gap-2 items-center"):
            for key, label, widget, source in STEP_FIELDS.get(step_type, []):
                field = self._step_field(step, base, key, label, widget, source)
                if key in ("__loop_target__", "message", "show", "state") and field is not None:
                    self._reference_picker(field, path)
                elif key == "condition" and field is not None:
                    self._reference_picker(field, path, bare=True)
            if step_type == "agent":
                self._history_select(step, base)

        if step_type == "script":
            self._render_script_code(step)

        if step_type == "hitl":
            self._render_form(step, base, path)

        if step_type == "decision":
            self._render_questions(step, base, path)

        if step_type == "tool":
            self._render_tool_info(step)

        # Conditions and HITL steps rarely need extra variables
        if step_type not in ("condition", "hitl") or step.get(inputs_key(step)):
            self._render_inputs(step, base, step_type, path)

        if errors:
            self._error_labels[path] = ui.label("").classes(
                "text-xs text-rose-600 whitespace-pre-line"
            )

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
                        ).tooltip(FIELD_HINTS["input_name"]).on(
                            "blur",
                            lambda e, n=name, b=base, k=key: self._rename_input(b + [k, n], e),
                        )
                        value_field = self._text_field(base + [key, name], None, classes="flex-1")
                        value_field.tooltip(FIELD_HINTS["input_value"])
                        self._reference_picker(value_field, path)
                        ui.button(
                            icon="delete",
                            on_click=lambda b=base, k=key, n=name: self._set_structural(b + [k, n], None),
                        ).props("flat round dense size=sm color=red").tooltip("Remove input")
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

    def _render_form(self, step: dict[str, Any], base: list, path: StepPath) -> None:
        """Editor for the fields a HITL reviewer fills in."""
        form = step.get("form")
        form = form if isinstance(form, list) else []
        form_path = base + ["form"]
        with ui.expansion(f"Form ({len(form)} fields)", icon="dynamic_form", value=True).classes(
            "w-full bg-slate-50 border border-slate-200 rounded-md"
        ).props("dense"):
            with ui.column().classes("w-full gap-1 p-1"):
                for index, spec in enumerate(form):
                    if isinstance(spec, dict):
                        self._render_form_field(spec, form_path + [index], form_path, index, path)
                ui.button(
                    "Add field", icon="add",
                    on_click=lambda p=form_path, f=form: self._add_form_field(p, f),
                ).props("flat dense size=sm color=primary no-caps").tooltip(FIELD_HINTS["form"])

    def _render_questions(self, step: dict[str, Any], base: list, path: StepPath) -> None:
        """The questions of a decision step: name, kind, the question, and
        its options / levels one per line."""
        questions = step.get("questions")
        questions = questions if isinstance(questions, dict) else {}
        q_path = base + ["questions"]
        with ui.expansion(f"Questions ({len(questions)})", icon="rule", value=True).classes(
            "w-full bg-slate-50 border border-slate-200 rounded-md"
        ).props("dense"):
            with ui.column().classes("w-full gap-1 p-1"):
                ui.label(FIELD_HINTS["questions"]).classes("text-[11px] text-slate-500")
                for name, question in questions.items():
                    if not isinstance(question, dict):
                        continue
                    kind = str(question.get("type") or "yes_no")
                    with ui.column().classes("w-full gap-1 p-1 bg-white border border-slate-200 rounded"):
                        with ui.row().classes("w-full items-center gap-1 no-wrap"):
                            ui.input("Name", value=str(name)).props("dense outlined").classes(
                                "w-32 font-mono text-xs"
                            ).tooltip("The answer is {{ steps.<step>.<name> }}").on(
                                "blur", lambda e, n=name: self._rename_input(q_path + [n], e))
                            ui.select(
                                DECISION_TYPES if kind in DECISION_TYPES else DECISION_TYPES + [kind],
                                value=kind, label="Kind",
                                on_change=lambda e, n=name: self._set_question_type(q_path + [n], e.value),
                            ).props("dense outlined options-dense").classes("w-28 text-xs")
                            instructions = self._text_field(q_path + [name, "instructions"], "Question",
                                                            classes="flex-1 min-w-[160px]")
                            self._reference_picker(instructions, path)
                            ui.button(
                                icon="delete", on_click=lambda n=name: self._set_structural(q_path + [n], None),
                            ).props("flat round dense size=sm color=red").tooltip("Remove question")
                        label = {"choice": "Options, one per line (key: description)",
                                 "score": "Levels, one per line, lowest first",
                                 "yes_no": "Optional: 'yes: …' and 'no: …'"}.get(kind, "Criteria")
                        ui.textarea(label, value=criteria_text(kind, question.get("criteria"))).props(
                            "dense outlined autogrow").classes("w-full text-xs font-mono").tooltip(
                            FIELD_HINTS["criteria"]).on(
                            "blur", lambda e, n=name, k=kind: self._set_criteria(q_path + [n], k, e.sender.value))
                        fields = ", ".join(f"{{{{ steps.{step.get('id')}.{name}.{f} }}}}"
                                           for f in DECISION_FIELDS.get(kind, []))
                        if fields:
                            ui.label(f"Answer: {fields}").classes("text-[10px] text-slate-500 font-mono")
                with ui.row().classes("gap-1"):
                    for kind in DECISION_TYPES:
                        ui.button(
                            f"Add {kind.replace('_', '/')}", icon="add",
                            on_click=lambda k=kind, qs=questions: self._add_question(q_path, qs, k),
                        ).props("flat dense size=sm color=primary no-caps")

    def _add_question(self, q_path: list, questions: dict, kind: str) -> None:
        if not self._can_edit():
            return
        number = 1
        while f"question_{number}" in questions:
            number += 1
        self.doc.set(q_path + [f"question_{number}"], new_question(kind))
        self._changed(structural=True)

    def _set_question_type(self, path: list, kind: str) -> None:
        """Another kind needs other criteria: keep them only where they fit."""
        if not self._can_edit():
            return
        criteria = self.doc.get(path + ["criteria"])
        self.doc.set(path + ["type"], kind)
        fits = (kind == "score" and isinstance(criteria, list)) or (kind == "choice" and criteria) or (
            kind == "yes_no" and isinstance(criteria, dict) and not set(criteria) - {"yes", "no"})
        if not fits:
            template = new_question(kind).get("criteria")
            if template is None:
                self.doc.delete(path + ["criteria"])
            else:
                self.doc.set(path + ["criteria"], template)
        self._changed(structural=True)

    def _set_criteria(self, path: list, kind: str, text: str) -> None:
        value = parse_criteria(kind, text)
        if value != self.doc.get(path + ["criteria"]):
            self._set_structural(path + ["criteria"], value)

    def _render_flow_inputs(self) -> None:
        """The flow's declared inputs (start form), same field editor."""
        fields = self.doc.get(["inputs"])
        fields = fields if isinstance(fields, list) else []
        missing = undeclared_input_refs(self.doc.get(["steps"]), fields)
        with ui.expansion(
            f"Flow inputs ({len(fields)})", icon="input", value=bool(fields or missing)
        ).classes("w-full bg-slate-50 border border-slate-200 rounded-md").props("dense") as box:
            box.tooltip(FIELD_HINTS["flow_inputs"])
            with ui.column().classes("w-full gap-1 p-1"):
                if not fields:
                    ui.label(
                        "Not declared: runs accept any inputs. Declare them to get a start "
                        "form and checked values."
                    ).classes("text-[11px] text-slate-500")
                for index, spec in enumerate(fields):
                    if isinstance(spec, dict):
                        self._render_form_field(spec, ["inputs", index], ["inputs"], index, None)
                with ui.row().classes("items-center gap-1"):
                    ui.button(
                        "Add input", icon="add",
                        on_click=lambda f=fields: self._add_flow_input(f),
                    ).props("flat dense size=sm color=primary no-caps")
                    if missing:
                        ui.button(
                            f"Declare from steps ({', '.join(n for n, _ in missing)})",
                            icon="playlist_add",
                            on_click=lambda m=missing: self._declare_inputs(m),
                        ).props("flat dense size=sm color=primary no-caps").tooltip(
                            FIELD_HINTS["declare_inputs"]
                        )

    def _declare_inputs(self, missing: list[tuple[str, str]]) -> None:
        if not self._can_edit():
            return
        self.doc.ensure_key_before(["inputs"], [], before="steps")
        for name, kind in missing:
            self.doc.append(["inputs"], {"name": name, "type": kind})
        ui.notify(f"Declared {', '.join(n for n, _ in missing)} — set types and defaults.", color="info")
        self._changed(structural=True)

    def _render_form_field(
        self, spec: dict[str, Any], field_path: list, form_path: list, index: int,
        path: StepPath | None,
    ) -> None:
        """One field of a HITL form (path = the step) or of the flow's
        inputs (path None: literal defaults, a description)."""
        kind = str(spec.get("type") or "text")
        flow_input = path is None
        with ui.row().classes(
            "w-full items-center gap-1 p-1 bg-white border border-slate-200 rounded"
        ):
            self._text_field(field_path + ["name"], "Name", classes="w-28", on_blur_only=True)
            types = FORM_FIELD_TYPES if flow_input else HITL_FIELD_TYPES
            ui.select(
                types if kind in types else types + [kind],
                value=kind,
                label="Type",
                on_change=lambda e, p=field_path: self._set_structural(p + ["type"], e.value),
            ).props("dense outlined options-dense").classes("w-28 text-xs")
            self._text_field(field_path + ["label"], "Label", classes="flex-1 min-w-[120px]")
            if kind in ("choice", "buttons"):
                options = spec.get("options")
                ui.input(
                    "Options (comma-separated)",
                    value=", ".join(str(o) for o in options) if isinstance(options, list) else "",
                ).props("dense outlined").classes("flex-1 min-w-[160px] text-xs").on(
                    "blur", lambda e, p=field_path: self._set_options(p, e.sender.value)
                )
            elif kind != "bool":
                default = self._text_field(field_path + ["default"], "Default", classes="flex-1 min-w-[160px]")
                if flow_input:
                    default.tooltip(FIELD_HINTS["input_default"])
                else:
                    default.tooltip(FIELD_HINTS["form_default"])
                    self._reference_picker(default, path)
            if kind != "bool":
                ui.checkbox(
                    "required",
                    value=spec.get("required", True) is not False,
                    # Required is the default: only 'required: false' is written
                    on_change=lambda e, p=field_path: self._set_structural(
                        p + ["required"], None if e.value else False
                    ),
                ).props("dense").classes("text-xs")
            ui.button(
                icon="delete", on_click=lambda p=form_path, i=index: self._remove_form_field(p, i)
            ).props("flat round dense size=sm color=red").tooltip("Remove field")
            if flow_input:
                self._text_field(field_path + ["description"], "Description (shown in the start form)",
                                 classes="w-full")

    def _add_flow_input(self, fields: list) -> None:
        if self._can_edit():
            self.doc.ensure_key_before(["inputs"], [], before="steps")
            self._add_form_field(["inputs"], fields, prefix="input")

    def _add_form_field(self, form_path: list, form: list, prefix: str = "field") -> None:
        if not self._can_edit():
            return
        names = {f.get("name") for f in form if isinstance(f, dict)}
        number = 1
        while f"{prefix}_{number}" in names:
            number += 1
        self.doc.append(form_path, {"name": f"{prefix}_{number}", "type": "text"})
        self._changed(structural=True)

    def _remove_form_field(self, form_path: list, index: int) -> None:
        if not self._can_edit():
            return
        self.doc.remove(form_path, index)
        self._changed(structural=True)

    def _set_options(self, field_path: list, raw: str) -> None:
        options = [o.strip() for o in (raw or "").split(",") if o.strip()]
        if options != self.doc.get(field_path + ["options"]):
            self._set_structural(field_path + ["options"], options or None)

    # --- field widgets -------------------------------------------------------

    def _text_field(
        self, path: list, label: str | None, classes: str = "", on_blur_only: bool = False,
        tab_to: list | None = None,
    ) -> ui.input:
        """`on_blur_only`: applied on leaving the field or ENTER, not per key
        (ids are references for other steps; only complete edits count).
        Applying rebuilds the cards; the cursor then goes back to where the
        user sent it: `tab_to` after TAB, the same field after ENTER."""
        value = self.doc.get(path)
        shown = input_text(value) if self._is_input(path) else "" if value is None else str(value)
        field = ui.input(label=label, value=shown).props(
            "dense outlined"
        ).classes(f"text-xs {classes}")
        self._fields[tuple(path)] = field
        if on_blur_only:
            def apply(focus: list | None = None, p: list = path, f: ui.input = field) -> None:
                current = self.doc.get(p)
                if (f.value or None) == (None if current is None else str(current)):
                    self._refocus = None  # only passing through: the cursor moves on by itself
                    return
                self._refocus = tuple(focus) if focus else None
                self._set_structural(p, f.value or None)

            field.on("keydown.enter", lambda e: apply(path))
            if tab_to:
                field.on("keydown.tab", lambda e: None if e.args.get("shiftKey") else setattr(
                    self, "_refocus", tuple(tab_to)), args=["shiftKey"])
            field.on("blur", lambda e: apply(self._refocus))
        else:
            field.on_value_change(lambda e, p=path: self._set(p, e.value))
        return field

    def _step_field(
        self, step: dict[str, Any], base: list, key: str, label: str, widget: str, source: Any
    ) -> ui.input | None:
        hint = FIELD_HINTS.get(key)
        if key == "__loop_target__":
            key = loop_target_key(step)
        path = base + [key]
        value = step.get(key)

        if widget == "number":
            number = ui.number(label, value=value, on_change=lambda e, p=path: self._set(
                p, None if e.value is None else int(e.value) if float(e.value).is_integer() else e.value
            )).props("dense outlined").classes("w-28 text-xs")
            if hint:
                number.tooltip(hint)
            return None
        if widget == "bool":
            box = ui.checkbox(label, value=bool(value), on_change=lambda e, p=path: self._set(
                p, True if e.value else None)).props("dense").classes("text-xs")
            if hint:
                box.tooltip(hint)
            return None
        if widget == "text":
            text = self._text_field(path, label, classes="flex-1 min-w-[140px]")
            if hint:
                text.tooltip(hint)
            return text

        options: Any = self._options(source)
        if value is not None and str(value) not in options:
            options = options + [str(value)]
        if source == "tasks":
            options = {task: self.task_labels.get(task, task) for task in options}
        else:
            options = labelled_options(key, options)
        described = isinstance(options, dict) and source != "tasks"
        select = ui.select(
            options,
            value=None if value is None else str(value),
            label=label,
            with_input=not described,  # typing would show the description
            # Agents/tasks only from the project's files (no typos); scripts
            # may also name a CLI command
            new_value_mode="add-unique" if source == "scripts" else None,
            on_change=lambda e, p=path, s=source, st=step, b=base: (
                self._on_task_selected(b, st, e.value) if s == "tasks"
                else self._on_flow_selected(b, st, e.value) if s == "flows"
                else self._on_tool_selected(b, st, e.value) if s == "tools"
                else self._set_structural(p, e.value) if s == "agents"
                else self._set(p, e.value)
            ),
        ).props("dense outlined options-dense").classes("min-w-[160px] flex-1 text-xs")
        if source == "flows" and step.get("type") == "loop":
            select.props("clearable")  # optional: a loop runs nested steps or a flow
        if described:
            # The list says what each option does; a tooltip would stay over
            # it while it is open. The field shows the bare value.
            select.add_slot("selected-item", "<span>{{ props.opt.label.split(':')[0] }}</span>")
        elif hint:
            select.tooltip(hint)
        if source in ("agents", "tasks"):
            with select.add_slot("append"):
                edit_pencil(source, lambda sel=select: sel.value)
                add_button(f"New {source[:-1]}").on(
                    "click.stop",
                    lambda s=source, st=step, b=base, p=path: self._create_for(s, st, b, p),
                )

    async def _create_for(self, source: str, step: dict[str, Any], base: list, path: list) -> None:
        """Creates a new agent/task file, uses it in this step and opens it
        in the inspector."""
        if not self._can_edit():
            return
        slug = await create_definition(self.api_client, source, self._options(source))
        if not slug:
            return
        options = self.agents if source == "agents" else self.tasks
        if slug not in options:
            options.append(slug)
            options.sort()
        if source == "tasks":
            await self._on_task_selected(base, step, slug)
        else:
            self._set_structural(path, slug)
        open_in_inspector(source, slug)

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

    def _reference_picker(self, field: ui.input, path: StepPath, bare: bool = False) -> None:
        """Small menu next to a value field that inserts a valid reference
        (flow input, earlier step result, loop variable). `bare` inserts
        the expression without {{ }} (for conditions)."""
        references = available_references(
            self.doc, path, {task: info[1] for task, info in self._task_info.items()}
        )
        with ui.button(icon="data_object").props("flat round dense size=sm color=primary") as button:
            button.tooltip("Insert a reference")
            with ui.menu().props("dense"):
                if not references:
                    ui.menu_item("Nothing to reference yet").props("disable")
                for label, expression in references:
                    if bare:
                        expression = expression.removeprefix("{{ ").removesuffix(" }}")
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
            {"inherit": "Flow default", "on": "Expose", "off": "Isolated"},
            value=value,
            label="Session history",
            on_change=lambda e, b=base: self._set_structural(
                b + ["session_history"], {"inherit": None, "on": True, "off": False}[e.value]
            ),
        ).props("dense outlined options-dense").classes("min-w-[170px] text-xs").tooltip(
            FIELD_HINTS["step_session_history"]
        )

    def _options(self, source: Any) -> list[str]:
        if source == "agents":
            return list(self.agents)
        if source == "tasks":
            return list(self.tasks)
        if source == "scripts":
            return script_names(self.doc.body)
        if source == "flows":
            return sorted(self.flows)
        if source == "tools":
            # Tools for a model only (skills, sub agents) are not offered
            return sorted(name for name, info in self.tools.items() if info.in_flows)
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
        if self._is_input(path) and isinstance(value, str):
            value = input_value(value)  # ["a@b.de"] is a list, as in the file
        if value in (None, "") and path[-1] not in ("name", "description") and not self._is_input(path):
            self.doc.delete(path)
        else:
            self.doc.set(path, "" if value is None else value)
        self._changed(structural=False)

    def _set_structural(self, path: list, value: Any) -> None:
        if not self._can_edit():
            return
        if path and path[-1] == "id":
            # A renamed step keeps its card open (the state is kept by id)
            old = str(self.doc.get(path))
            if old in self._open and value is not None:
                self._open[str(value)] = self._open.pop(old)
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
        details = await self._task_details(task_id)
        if details is None:
            ui.notify(f"Could not read task '{task_id}'.", color="warning")
            return
        mapping = self.doc.get(mapping_path) or {}
        added = [v for v in details[0] if v not in mapping]
        for variable in added:
            self.doc.set(mapping_path + [variable], f"{{{{ inputs.{variable} }}}}")
        # Notify before the rebuild: it deletes the button this handler runs in
        ui.notify(
            f"Added {', '.join(added)}" if added else "All task variables are already mapped",
            color="info",
        )
        if added:
            self._changed(structural=True)

    async def _on_task_selected(self, base: list, step: dict[str, Any], task_id: str | None) -> None:
        """Selecting a task maps its input_variables right away (as flow
        inputs by default), so the run form gets the fields and nothing is
        left unmapped by accident."""
        if not self._can_edit():
            return
        self.doc.set(base + ["task_id"], task_id)
        added: list[str] = []
        if task_id:
            details = await self._task_details(task_id)
            if details:
                mapping_path = base + [inputs_key(step)]
                mapping = self.doc.get(mapping_path) or {}
                for variable in details[0]:
                    if variable not in mapping:
                        self.doc.set(mapping_path + [variable], f"{{{{ inputs.{variable} }}}}")
                        added.append(variable)
        if added:
            # Notify before the rebuild: it deletes the select this handler runs in
            self._notify_mapped(added)
        self._changed(structural=True)

    def _notify_mapped(self, added: list[str]) -> None:
        ui.notify(f"Mapped {', '.join(added)} to flow inputs — adjust them in the step.", color="info")

    def _on_tool_selected(self, base: list, step: dict[str, Any], name: str | None) -> None:
        """Like a task: selecting a tool maps its required arguments right
        away (as flow inputs; many are constants, change them in place)."""
        if not self._can_edit():
            return
        self.doc.set(base + ["tool"], name)
        info = self.tools.get(name or "")
        mapping_path = base + [inputs_key(step)]
        mapping = self.doc.get(mapping_path) or {}
        added = [p.name for p in (info.parameters if info else []) if p.required and p.name not in mapping]
        for arg in added:
            self.doc.set(mapping_path + [arg], f"{{{{ inputs.{arg} }}}}")
        if added:
            self._notify_mapped(added)
        self._changed(structural=True)

    def _render_tool_info(self, step: dict[str, Any]) -> None:
        """What the selected tool does and takes, below its card fields."""
        info = self.tools.get(str(step.get("tool") or ""))
        if info is None:
            return
        with ui.column().classes("w-full gap-0 text-[11px] text-slate-500"):
            ui.label(info.summary)
            if info.parameters:
                ui.label("Arguments: " + ", ".join(
                    f"{p.name}{'' if p.required else '?'} ({p.type})" for p in info.parameters))
            if info.data_note:
                ui.label(f"Result: {info.data_note}").classes("text-slate-600")
            if info.flow_note:
                ui.label(("Not for flows: " if not info.in_flows else "") + info.flow_note).classes(
                    "text-amber-700" if info.in_flows else "text-red-700")
            if info.approval and not step.get("approve"):
                ui.label(f"Needs approval: {info.approval} — set Approve for such calls.").classes("text-amber-700")

    def _on_flow_selected(self, base: list, step: dict[str, Any], flow_id: str | None) -> None:
        """Like a task: selecting a flow maps its declared inputs right away
        (a flow step: as flow inputs of this flow; a loop passes the item as
        the input named like its item variable, so that one is left out)."""
        if not self._can_edit():
            return
        if not flow_id:
            self.doc.delete(base + ["flow_ref"])
            self._changed(structural=True)
            return
        self.doc.set(base + ["flow_ref"], flow_id)
        mapping_path = base + [inputs_key(step)]
        mapping = self.doc.get(mapping_path) or {}
        skip = {"items", "over", "loop_over"}
        if step.get("type") == "loop":
            skip.add(str(step.get("item_var") or "item"))
        added = [n for n in self.flows.get(flow_id, []) if n not in mapping and n not in skip]
        for name in added:
            self.doc.set(mapping_path + [name], f"{{{{ inputs.{name} }}}}")
        if added:
            self._notify_mapped(added)
        self._changed(structural=True)

    def _insert_step(self, parent: StepPath, index: int, step_type: str) -> None:
        if not self._can_edit():
            return
        siblings = self.doc.get(list_path(parent + (index,))) or []
        previous = siblings[index - 1] if 0 < index <= len(siblings) else None
        step = new_step(
            step_type,
            all_step_ids(self.doc),
            script_names(self.doc.body),
            previous_id=str(previous.get("id")) if isinstance(previous, dict) else None,
        )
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

    def _report_dirty(self) -> None:
        if self.on_dirty:
            self.on_dirty(self.doc.text if self.dirty else None)

    def _changed(self, structural: bool) -> None:
        self.dirty = True
        self._report_dirty()
        self._push_source()
        self._validate()
        if structural:
            self._rebuild_cards()
        else:
            self._show_errors()
        self._update_toolbar()

    # --- source view ---------------------------------------------------------

    def _push_source(self) -> None:
        """Tells the file view (flow inspector) about the new text."""
        if self.on_text_changed:
            self.on_text_changed(self.doc.text)

    def apply_text_now(self, text: str) -> None:
        self._pending_source = text
        self._apply_pending_source()

    def apply_text(self, text: str) -> None:
        """Full file text edited elsewhere (flow inspector); applied on the
        next timer tick, invalid YAML is reported instead of applied."""
        self._pending_source = text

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
        self._report_dirty()
        self._validate()
        self._rebuild_cards()
        self._update_toolbar()

    # --- validation / status -------------------------------------------------

    def _validate(self) -> None:
        # Schema problems locally (instant); file and mapping checks by the
        # backend, debounced (agents/tasks existence included there)
        self._report = validate_flow(self.doc, self.flow.id)
        self._check_pending = True

    async def _run_server_check(self) -> None:
        if not self._check_pending or self._source_error:
            return
        self._check_pending = False
        problems, err = await self.api_client.flows.check(self.doc.text, self.flow.id)
        if err:
            return  # keep the last result; a transient error is no reason to alarm
        self._server_problems = problems or []
        self._show_errors()
        self._update_toolbar()

    def _problems_for(self, path: StepPath) -> list[tuple[str, str]]:
        """(severity, message) for a step path; () is the flow header."""
        local = self._report.steps.get(path, []) if path else [
            m for m in self._report.header if not is_trigger_problem(m)]
        items = [("error", m) for m in local]
        items += [(p.severity, p.message) for p in self._server_problems
                  if tuple(p.step_path) == path and not (not path and is_trigger_problem(p.field or ""))]
        return items

    def _counts(self) -> tuple[int, int]:
        errors = self._report.count + sum(p.severity == "error" for p in self._server_problems)
        warnings = sum(p.severity == "warning" for p in self._server_problems)
        return errors, warnings

    def _show_errors(self) -> None:
        trigger_cards.refresh(self, self._report.header, self._server_problems)
        box = getattr(self, "_header_box", None)
        if box is not None:
            # Closed, the flow's header still says what is wrong in it (and its triggers)
            items = self._problems_for(()) + [
                ("error", m) for m in self._report.header if is_trigger_problem(m)] + [
                (p.severity, p.message) for p in self._server_problems
                if not p.step_path and is_trigger_problem(p.field or "")]
            box.props(f'caption="{trigger_cards.problem_count(items)}"' if items else "remove=caption")
        targets = list(self._error_labels.items())
        if self._header_errors:
            targets.append(((), self._header_errors))
        for path, label in targets:
            items = self._problems_for(path)
            label.set_text("\n".join(("✖ " if sev == "error" else "⚠ ") + msg for sev, msg in items))
            color = "text-rose-600" if any(sev == "error" for sev, _ in items) else "text-amber-700"
            label.classes(replace=f"text-xs whitespace-pre-line {color}")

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
        if not self.problems_label:
            return
        base = "text-xs truncate min-w-0 "
        if self._source_error:
            self.problems_label.set_text(f"Source: {self._source_error}")
            self.problems_label.classes(replace=base + "text-rose-600")
        elif any(self._counts()):
            errors, warnings = self._counts()
            parts = [f"{errors} error(s)"] if errors else []
            parts += [f"{warnings} warning(s)"] if warnings else []
            self.problems_label.set_text(" · ".join(parts) + " — see the marked cards")
            self.problems_label.classes(
                replace=base + ("text-rose-600" if errors else "text-amber-700")
            )
        else:
            self.problems_label.set_text("No problems")
            self.problems_label.classes(replace=base + "text-emerald-700")
