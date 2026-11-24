"""
Visual Agent Forge - Block Editor
=================================
A second way to edit a flow, after Apple's Automator (and a little
Scratch): each step is a block with its title ("Ask an agent") and its
settings as labelled rows, every value a pill: a reference with a readable
name (Input · zeugnis, Sätze zuordnen › saetze), or a fixed value. A loop
or an "If" holds its steps inside, up to its end; an action library on the
right adds steps at the blue line, and a new step's inputs are filled in
from what comes before it, as Automator passes one action's result on.

It edits the same FrontmatterDocument as the card editor (it is one, with
other cards): saving, checking, the file view and the details of a step
(id, form, questions, code, adding and removing inputs) are the card
editor's. The flow file stays the truth; what the blocks show is read
from it.
"""

from __future__ import annotations

import copy
from typing import Any

from nicegui import ui

from visual_agent_forge.frontend.components.flow_ui.flow_blocks_model import (
    BRANCH_LABEL,
    END_LABEL,
    IN_SLOTS,
    PASSES_ON,
    SLOTS,
    TITLES,
    TOOLS_PREFIX,
    TYPE_COLOR,
    Action,
    library,
    move_target,
    prefill,
    rewire,
    scope_for,
    script_params,
    tool_groups,
    segments,
    source_of,
)
from visual_agent_forge.frontend.components.definition_files import create_definition
from visual_agent_forge.frontend.components.flow_ui.flow_editor import FlowEditor
from visual_agent_forge.frontend.components.flow_ui.flow_editor_model import (
    input_text,
    StepPath,
    available_references,
    child_path,
    doc_path,
    inputs_key,
    list_path,
    loop_target_key,
    append_script,
    nested_lists,
    result_fields,
    undeclared_input_refs,
)
from visual_agent_forge.frontend.components.flow_ui.step_card import TYPE_ICON

# Slots that name a file or a tool: chosen from a list
SELECT_SLOTS = {"agent_id": "agents", "task_id": "tasks", "tool": "tools", "flow_ref": "flows", "script": "scripts"}
# Slots written as an expression without {{ }}
BARE_SLOTS = {"condition"}
PILL = "rounded-full px-2 py-[1px] text-[11px] font-medium whitespace-nowrap max-w-full truncate"
LABEL = "w-24 flex-none text-right text-[11px] text-slate-500 truncate"


class BlockEditor(FlowEditor):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # Where the library adds a step: (parent path, index); None = the end
        self._target: tuple[StepPath, int] | None = None
        self._query = ""
        self._details: set[str] = set()  # step ids whose details are open
        self._dragging: StepPath | None = None  # the block being dragged
        self._dragging_action: Action | None = None  # or an action from the library
        self._inputs_open = False  # the input block's editor shown
        # Library groups the user opened: the steps open, the tool areas
        # (some 50 tools) closed until wanted; a search opens all it finds
        self._open_groups: set[str] = {"Steps"}
        self._in_input_block = False  # the flow inputs render there, not in the header

    # --- layout --------------------------------------------------------------

    def _render_body(self) -> None:
        with ui.row().classes("w-full h-[calc(100vh-190px)] gap-2 no-wrap"):
            with ui.column().classes(
                "flex-1 min-w-0 h-full gap-0 border border-slate-200 rounded-lg bg-slate-100 overflow-hidden"
            ):
                with ui.column().classes("w-full flex-1 min-h-0 overflow-y-auto overflow-x-hidden gap-0"):
                    self.cards_box = ui.column().classes("w-full max-w-3xl min-w-0 gap-0 p-3 items-stretch")
            with ui.column().classes(
                "w-64 flex-none h-full gap-2 p-2 border border-slate-200 rounded-lg bg-white overflow-hidden"
            ):
                self._render_library()

    def _render_library(self) -> None:
        ui.input(placeholder="Search actions", on_change=lambda e: self._search(e.value)).props(
            "dense outlined clearable").classes("w-full text-xs")
        ui.label("Drag an action between two blocks, or click it to add it at the blue line.").classes(
            "text-[11px] text-slate-500")
        with ui.column().classes("w-full flex-1 min-h-0 overflow-y-auto gap-0"):
            self._library_view()

    @ui.refreshable
    def _library_view(self) -> None:
        searching = bool(self._query.strip())
        tools_heading = False
        for group, actions in library(self.tools, self._query):
            # "Tools" once above the tool areas, then only their names
            area = group.removeprefix(TOOLS_PREFIX)
            if area != group and not tools_heading:
                tools_heading = True
                ui.label("Tools").classes(
                    "w-full px-1 pt-3 pb-1 text-[10px] font-bold uppercase tracking-wider text-slate-400")
            expansion = ui.expansion(
                f"{area} ({len(actions)})", value=searching or group in self._open_groups,
                on_value_change=lambda e, g=group: self._toggle_group(g, e.value),
            ).props("dense dense-toggle header-class='py-0 min-h-0 text-[10px] font-bold uppercase "
                    f"tracking-wider text-slate-500 {'pl-3 pr-1' if area != group else 'px-1'}'").classes("w-full")
            # The expansion's own content spaces its children: a column keeps the rows tight
            with expansion, ui.column().classes("w-full gap-0"):
                self._library_actions(actions)

    def _toggle_group(self, group: str, opened: bool) -> None:
        if self._query.strip():
            return  # a search opens what it finds; it does not change what the user opened
        (self._open_groups.add if opened else self._open_groups.discard)(group)

    def _library_actions(self, actions: list[Action]) -> None:
        for action in actions:
            color = TYPE_COLOR.get(action.step_type, "slate")
            # Clicked: added at the blue line; dragged: added where it is dropped
            with ui.row().classes(
                "w-full items-center gap-2 no-wrap px-1 py-[3px] rounded-md cursor-grab hover:bg-slate-100"
            ).props('draggable="true"').on("click", lambda _, a=action: self._add_action(a)).on(
                "dragstart", lambda _, a=action: setattr(self, "_dragging_action", a),
                js_handler="(e) => { e.dataTransfer.setData('text/plain', 'action'); "
                           "e.dataTransfer.effectAllowed = 'copy'; emit(); }",
            ).on("dragend", lambda _: setattr(self, "_dragging_action", None)) as row:
                ui.icon(TYPE_ICON.get(action.step_type, "add")).classes(
                    f"text-sm text-white bg-{color}-500 rounded p-[3px] flex-none")
                ui.label(action.label).classes("text-xs text-slate-800 truncate")
            if action.description:
                row.tooltip(action.description)

    def _search(self, value: str | None) -> None:
        self._query = value or ""
        self._library_view.refresh()

    def _rebuild_cards(self) -> None:
        if not self.cards_box:
            return
        self.cards_box.clear()
        self._error_labels = {}
        self._code_editors = {}
        self._fields = {}
        with self.cards_box:
            # Open stays open: a field left (a trigger's schedule) redraws the cards
            with ui.expansion("Flow: name, description, result, triggers", icon="tune",
                              value=self._open.get("flow:header", False)).classes(
                "w-full bg-white border border-slate-200 rounded-lg text-xs mb-2"
            ).props("dense") as header:
                header.on_value_change(lambda e: self._open.__setitem__("flow:header", e.value))
                self._header_box = header
                self._render_header()
            with ui.row().classes("items-center gap-3 px-1 pb-1 text-[11px] text-slate-500"):
                for label, classes in (("input of the flow", "bg-emerald-100 text-emerald-800"),
                                       ("result of a step", "bg-sky-100 text-sky-800"),
                                       ("item of a repeat", "bg-amber-100 text-amber-800"),
                                       ("fixed value", "bg-slate-100 text-slate-700")):
                    ui.label(label).classes(f"{PILL} {classes}")
            self._input_block()
            steps = self.doc.get(["steps"]) or []
            self._render_step_list(steps if isinstance(steps, list) else [], ())
        self._show_errors()

    def _render_flow_inputs(self) -> None:
        """The flow's inputs have a block of their own, the first one."""
        if self._in_input_block:
            super()._render_flow_inputs()

    def _input_block(self) -> None:
        """The first block, as Automator's "Get input": what a run asks for,
        and as OUT the green pills later blocks take."""
        fields = [f for f in self.doc.get(["inputs"]) or [] if isinstance(f, dict) and f.get("name")]
        missing = undeclared_input_refs(self.doc.get(["steps"]), self.doc.get(["inputs"]))
        with ui.column().classes("w-full gap-0 rounded-lg bg-white border border-slate-200 shadow-sm overflow-hidden"):
            with ui.row().classes("w-full items-center gap-2 no-wrap px-2 py-1 bg-emerald-50 "
                                  "border-b border-emerald-100"):
                ui.icon("input").classes("text-sm text-white bg-emerald-500 rounded p-[3px] flex-none")
                ui.label("Flow input").classes("text-xs font-semibold text-slate-800 truncate flex-1")
                ui.button(icon="edit", on_click=self._toggle_inputs).props(
                    f"flat round dense size=xs color={'primary' if self._inputs_open else 'grey-7'}"
                ).tooltip("Hide the inputs' settings" if self._inputs_open
                          else "Edit the inputs: name, type, default, add one")
            with ui.row().classes("w-full gap-0 no-wrap items-stretch"):
                with ui.column().classes("flex-1 min-w-0 gap-1 px-2 py-2"):
                    ui.label("ASKED AT THE START").classes("text-[10px] font-bold tracking-wider text-slate-400")
                    if not fields:
                        ui.label("nothing: a run starts without a form").classes("text-[11px] text-slate-400")
                    for spec in fields:
                        details = str(spec.get("type") or "text")
                        if spec.get("default") not in (None, ""):
                            default = " ".join(str(spec["default"]).split())
                            details += f" · default {default[:30]}{'…' if len(default) > 30 else ''}"
                        if spec.get("required") is False:
                            details += " · optional"
                        with ui.row().classes("w-full items-center gap-2 no-wrap min-w-0 overflow-hidden"):
                            ui.label(str(spec.get("label") or spec["name"])).classes(
                                "text-[11px] text-slate-700 truncate flex-none max-w-[60%]")
                            ui.label(details).classes("text-[10px] text-slate-400 truncate")
                    if missing:
                        with ui.row().classes("items-center gap-1"):
                            ui.label("used but not declared: " + ", ".join(n for n, _ in missing)).classes(
                                "text-[11px] text-amber-700")
                            ui.button("declare", on_click=lambda m=missing: self._declare_inputs(m)).props(
                                "flat dense size=xs no-caps color=primary")
                with ui.column().classes("w-44 flex-none gap-1 px-2 py-2 border-l border-slate-100 bg-slate-50/60"):
                    ui.label("OUT").classes("text-[10px] font-bold tracking-wider text-slate-400")
                    for spec in fields:
                        with ui.row().classes("items-center gap-1 no-wrap min-w-0"):
                            ui.icon("arrow_right_alt").classes("text-base text-slate-400 flex-none")
                            ui.label(str(spec["name"])).classes(f"{PILL} bg-emerald-100 text-emerald-800").tooltip(
                                f"Later steps use it as {{{{ inputs.{spec['name']} }}}}")
            if self._inputs_open:
                with ui.column().classes("w-full gap-2 p-2 bg-slate-50 border-t border-slate-200"):
                    self._in_input_block = True
                    try:
                        super()._render_flow_inputs()
                    finally:
                        self._in_input_block = False

    def _toggle_inputs(self) -> None:
        self._inputs_open = not self._inputs_open
        self._rebuild_cards()

    # --- blocks --------------------------------------------------------------

    def _render_step_list(self, steps: list[Any], parent: StepPath) -> None:
        for index, step in enumerate(steps):
            self._gap(parent, index)
            if isinstance(step, dict):
                self._render_step_card(step, parent + (index,), len(steps))
        self._gap(parent, len(steps), last=True)

    def _is_target(self, parent: StepPath, index: int) -> bool:
        if self._target is None:
            top = self.doc.get(["steps"]) or []
            return parent == () and index == (len(top) if isinstance(top, list) else 0)
        return self._target == (parent, index)

    def _gap(self, parent: StepPath, index: int, last: bool = False) -> None:
        """The joint between two blocks: a click makes it the place where
        the next action goes (blue)."""
        target = self._is_target(parent, index)
        with ui.row().classes("w-full items-center gap-2 cursor-pointer group h-4 pl-4 rounded").on(
            "click", lambda _, p=parent, i=index: self._set_target(p, i)
        ).props(f'data-gap="{"-".join(str(x) for x in (*parent, index))}"').on(
            # A dragged block can be dropped here: dragover/enter/leave stay in the browser
            "dragover", js_handler="(e) => e.preventDefault()"
        ).on(
            "dragenter", js_handler="(e) => { e.currentTarget.style.background = '#7dd3fc'; }"
        ).on(
            "dragleave", js_handler="(e) => { e.currentTarget.style.background = ''; }"
        ).on(
            "drop", lambda _, p=parent, i=index: self._drop(p, i),
            js_handler="(e) => { e.preventDefault(); e.currentTarget.style.background = ''; emit(); }",
        ):
            if target:
                ui.element("div").classes("flex-1 rounded bg-sky-500 h-[3px]")
            else:
                ui.element("div").classes("w-[2px] h-full bg-slate-300 group-hover:bg-sky-300")
                ui.element("div").classes("flex-1 h-[2px] rounded bg-transparent group-hover:bg-sky-200")
        if target and last and not parent and index == 0:
            ui.label("Add the first step from the library on the right.").classes("text-xs text-slate-500 pl-4")

    def _set_target(self, parent: StepPath, index: int) -> None:
        self._target = (parent, index)
        self._rebuild_cards()

    def _render_step_card(self, step: dict[str, Any], path: StepPath, siblings: int) -> None:
        step_type = str(step.get("type", ""))
        step_id = str(step.get("id", ""))
        color = TYPE_COLOR.get(step_type, "slate")
        base = doc_path(path)
        scope = scope_for(self.doc.get(["steps"]), path)

        with ui.column().classes("w-full gap-0 rounded-lg bg-white border border-slate-200 shadow-sm overflow-hidden"):
            # Title bar, as an Automator action
            with ui.row().classes(f"w-full items-center gap-2 no-wrap px-2 py-1 bg-{color}-50 "
                                  f"border-b border-{color}-100 cursor-grab").props('draggable="true"').on(
                "dragstart", lambda _, p=path: self._start_drag(p),
                js_handler="(e) => { e.dataTransfer.setData('text/plain', 'block'); "
                           "e.dataTransfer.effectAllowed = 'move'; emit(); }",
            ).on("dragend", lambda _: setattr(self, "_dragging", None)):
                ui.icon("drag_indicator").classes("text-sm text-slate-400 flex-none").tooltip(
                    "Drag the block to another place (between two blocks, into a repeat or an If)")
                ui.icon(TYPE_ICON.get(step_type, "help_outline")).classes(
                    f"text-sm text-white bg-{color}-500 rounded p-[3px] flex-none")
                ui.label(str(step.get("name") or TITLES.get(step_type, step_type or "Step"))).classes(
                    "text-xs font-semibold text-slate-800 truncate flex-1")
                self._block_menu(path, siblings, step_id)
            # What the step is: label | pill, one per row
            settings = SLOTS.get(step_type, [])
            if settings:
                with ui.column().classes("w-full gap-1 px-2 pt-2"):
                    for label, key in settings:
                        with ui.row().classes("w-full items-center gap-3 no-wrap min-w-0"):
                            ui.label(label).classes(LABEL)
                            self._slot(step, base, path, key, scope)
            self._in_out(step, base, path, scope, color)
            self._error_labels[path] = ui.label("").classes("text-xs text-rose-600 whitespace-pre-line px-2")
            if step_id in self._details:
                with ui.column().classes("w-full gap-2 p-2 bg-slate-50 border-t border-slate-200"):
                    self._render_card_fields(step, path, errors=False)

        nested = nested_lists(step)
        if nested:
            # Scratch's C-block: the steps inside, a bar on the left, a cap at the end
            for marker, steps in nested:
                label = BRANCH_LABEL.get(marker) if marker else None
                if label:
                    # Same look as the end cap: Then, Else, End if read as one structure
                    ui.label(label).classes(
                        f"ml-4 mt-1 w-28 text-[11px] font-semibold text-{color}-800 bg-{color}-100 "
                        "rounded-t-lg rounded-br-lg px-2 py-[2px]")
                with ui.column().classes(f"ml-4 gap-0 border-l-4 border-{color}-300 pl-3 w-[calc(100%-1rem)]"):
                    self._render_step_list(steps if isinstance(steps, list) else [], child_path(path, marker))
            ui.label(END_LABEL.get(step_type, "End")).classes(
                f"w-40 text-[11px] font-semibold text-{color}-800 bg-{color}-100 rounded-b-lg rounded-tr-lg "
                "px-2 py-[2px]")

    def _in_out(self, step: dict[str, Any], base: list, path: StepPath, scope: Any, color: str) -> None:
        """Two columns: IN, where each input comes from → what the step calls
        it; OUT, the result later steps use, with its known fields."""
        step_type = str(step.get("type", ""))
        step_id = str(step.get("id", ""))
        rows: list[tuple[str, list]] = []
        for label, key in IN_SLOTS.get(step_type, []):
            key = loop_target_key(step) if key == "__loop_target__" else key
            if key != "show" or step.get("show") is not None:
                rows.append((label, base + [key]))
        key = inputs_key(step)
        mapping = step.get(key)
        rows += [(str(name), base + [key, name]) for name in (mapping if isinstance(mapping, dict) else {})]
        fields = result_fields(step, {task: info[1] for task, info in self._task_info.items()})
        with ui.row().classes("w-full gap-0 no-wrap items-stretch mt-1"):
            with ui.column().classes("flex-1 min-w-0 gap-1 px-2 py-2"):
                ui.label("IN").classes("text-[10px] font-bold tracking-wider text-slate-400")
                if not rows:
                    ui.label("—").classes("text-[11px] text-slate-400")
                for name, value_path in rows:
                    with ui.row().classes("w-full items-center gap-2 no-wrap min-w-0"):
                        self._value(value_path, self.doc.get(value_path), path, scope, grow=False)
                        ui.icon("arrow_right_alt").classes("text-base text-slate-400 flex-none")
                        ui.label(name).classes("text-[11px] font-mono text-slate-600 flex-none truncate")
            with ui.column().classes("w-44 flex-none gap-1 px-2 py-2 border-l border-slate-100 bg-slate-50/60"):
                ui.label("OUT").classes("text-[10px] font-bold tracking-wider text-slate-400")
                with ui.row().classes("items-center gap-1 no-wrap min-w-0"):
                    ui.icon("arrow_right_alt").classes("text-base text-slate-400 flex-none")
                    ui.label(step_id).classes(f"{PILL} bg-sky-100 text-sky-800").tooltip(
                        f"Later steps use it as {{{{ steps.{step_id} }}}}")
                for name in fields[:8]:
                    ui.label(f"› {name}").classes("text-[11px] font-mono text-slate-500 pl-6 truncate")
                if step_type == "loop":
                    ui.label("one result per item").classes("text-[10px] text-slate-400 pl-6")
                elif step_type == "condition":
                    ui.label("of the branch that ran").classes("text-[10px] text-slate-400 pl-6")

    def _start_drag(self, path: StepPath) -> None:
        self._dragging = path

    async def _drop(self, parent: StepPath, index: int) -> None:
        """An action from the library is added where it was dropped; a
        dragged block is taken out and put in there."""
        action, self._dragging_action = self._dragging_action, None
        if action is not None:
            self._target = (parent, index)
            # This runs in the gap it was dropped on, which the rebuild deletes:
            # in the blocks' column, which stays, messages and dialogs still have a place
            if self.cards_box is not None:
                with self.cards_box:
                    await self._add_action(action)
            else:
                await self._add_action(action)
            return
        source, self._dragging = self._dragging, None
        if source is None or not self._can_edit():
            return
        target = move_target(source, parent, index)
        if target is None:
            return
        block = copy.deepcopy(self.doc.get(doc_path(source)))
        if not isinstance(block, dict):
            return
        self.doc.remove(list_path(source), source[-1])
        new_parent, new_index = target
        if not isinstance(self.doc.get(list_path(new_parent + (new_index,))), list):
            self.doc.set(list_path(new_parent + (new_index,)), [])
        self.doc.insert(list_path(new_parent + (new_index,)), new_index, block)
        self._target = None
        self._changed(structural=True)

    def _block_menu(self, path: StepPath, siblings: int, step_id: str) -> None:
        """Edit and delete, right in the title bar (moving is dragging)."""
        open_details = step_id in self._details
        ui.button(icon="edit", on_click=lambda: self._toggle_details(step_id)).props(
            f"flat round dense size=xs color={'primary' if open_details else 'grey-7'}"
        ).tooltip("Hide the details" if open_details else "Details: id, name, inputs, form, questions, code")
        ui.button(icon="close", on_click=lambda: self._delete_step(path)).props(
            "flat round dense size=xs color=grey-7").tooltip("Delete this block (Revert undoes unsaved changes)")

    def _toggle_details(self, step_id: str) -> None:
        self._details.symmetric_difference_update({step_id})
        self._rebuild_cards()

    # --- slots, values, pills ------------------------------------------------

    def _slot(self, step: dict[str, Any], base: list, path: StepPath, key: str, scope: Any) -> None:
        if key in SELECT_SLOTS:
            self._select_slot(step, base, key)
            return
        if key == "__loop_target__":
            key = loop_target_key(step)
        self._value(base + [key], step.get(key), path, scope, bare=key in BARE_SLOTS)

    def _select_slot(self, step: dict[str, Any], base: list, key: str) -> None:
        source = SELECT_SLOTS[key]
        value = step.get(key)
        options = self._options(source)
        if value and str(value) not in options:
            options.append(str(value))
        color = TYPE_COLOR.get(str(step.get("type")), "slate")

        def choose(option: str) -> Any:
            if key == "task_id":
                return self._on_task_selected(base, step, option)
            if key == "tool":
                return self._on_tool_selected(base, step, option)
            if key == "flow_ref":
                return self._on_flow_selected(base, step, option)
            if key == "script":
                return self._on_script_selected(base, step, option)
            return self._set_structural(base + [key], option)

        pill = ui.label(str(value) if value else "choose …").classes(
            f"{PILL} bg-{color}-100 text-{color}-800 cursor-pointer" + ("" if value else " italic"))
        if key == "tool":
            self._tool_menu(pill, value, choose)
            return
        with pill, ui.menu() as menu:
            with ui.column().classes("w-80 gap-1 p-2"):
                search = ui.input(placeholder="Search").props("dense outlined clearable autofocus").classes(
                    "w-full text-xs")

                @ui.refreshable
                def items() -> None:
                    words = (search.value or "").lower().split()
                    labels = self.task_labels if key == "task_id" else {}
                    shown = [o for o in options if all(w in labels.get(o, o).lower() for w in words)]
                    with ui.column().classes("w-full gap-0 max-h-80 overflow-y-auto"):
                        if not shown:
                            ui.label("Nothing found").classes("text-xs text-slate-400 p-1")
                        for option in shown[:200]:
                            ui.item(labels.get(option, option),
                                    on_click=lambda _, o=option: (menu.close(), choose(o))[1]).props(
                                "dense clickable").classes("text-xs" + (" font-bold" if option == value else ""))

                items()
                search.on_value_change(lambda _: items.refresh())

    def _tool_menu(self, pill: Any, value: Any, choose: Any) -> None:
        """The tools by area, each with what it does, searchable: about fifty
        names in one list are no choice."""
        with pill, ui.menu() as menu:
            with ui.column().classes("w-[420px] gap-1 p-2"):
                search = ui.input(placeholder="Search tools: name or what it does").props(
                    "dense outlined clearable autofocus").classes("w-full text-xs")

                @ui.refreshable
                def items() -> None:
                    groups = tool_groups(self.tools, search.value or "")
                    with ui.column().classes("w-full gap-0 max-h-96 overflow-y-auto"):
                        if not groups:
                            ui.label("Nothing found").classes("text-xs text-slate-400 p-1")
                        for label, entries in groups:
                            ui.label(label).classes(
                                "text-[10px] font-bold uppercase tracking-wider text-slate-400 mt-2 px-1")
                            for name, summary in entries:
                                with ui.column().classes(
                                    "w-full gap-0 px-2 py-1 rounded cursor-pointer hover:bg-sky-50"
                                    + (" bg-sky-50" if name == value else "")
                                ).on("click", lambda _, n=name: (menu.close(), choose(n))[1]):
                                    ui.label(name).classes("text-xs font-semibold text-slate-800")
                                    if summary:
                                        ui.label(summary).classes("text-[11px] text-slate-500 leading-tight line-clamp-2")

                items()
                search.on_value_change(lambda _: items.refresh())

    def _value(self, path: list, value: Any, step_path: StepPath, scope: Any, bare: bool = False,
               grow: bool = True) -> None:
        """A value as pills: references with their readable name, fixed
        text as a grey pill. A click opens it for editing, with the
        references the step may use one click away."""
        # A condition is read as a line of code with pills in it: it wraps, nothing is cut
        layout = "flex-wrap gap-y-1" if bare else "no-wrap overflow-hidden"
        layout += " flex-1" if grow else " flex-shrink"
        with ui.row().classes(f"items-center gap-1 cursor-pointer min-w-0 {layout}") as box:
            shown = input_text(value) if isinstance(value, (list, dict)) else value
            parts = [p for p in segments(shown, scope, bare=bare) if p.kind == "ref" or p.text.strip()]
            if not parts:
                ui.label("empty").classes(f"{PILL} border border-dashed border-slate-300 text-slate-400 italic")
            for part in parts:
                if part.kind == "ref":
                    ui.label(part.label).classes(
                        f"{PILL} {self._pill_color(part.text)}" + (" max-w-none" if bare else "")
                    ).tooltip(part.text)
                elif bare:
                    ui.label(part.text.strip()).classes("text-[11px] font-mono text-slate-600")
                else:
                    ui.label(part.text.strip()).classes(f"{PILL} bg-slate-100 text-slate-700 font-normal")
            with ui.menu().props("anchor='bottom left' self='top left'") as menu:
                with ui.column().classes("w-[460px] gap-2 p-3"):
                    field = ui.textarea(value=input_text(value)).props(
                        "dense outlined autogrow").classes("w-full text-xs font-mono")
                    field.on_value_change(lambda e, p=path: self._set(p, e.value))
                    references = available_references(
                        self.doc, step_path, {task: info[1] for task, info in self._task_info.items()})
                    if references:
                        ui.label("Insert").classes("text-[10px] font-bold uppercase text-slate-400")
                        with ui.row().classes("w-full gap-1"):
                            for _, expression in references:
                                inserted = expression[3:-3] if bare else expression
                                label = next((s.label for s in segments(expression, scope) if s.kind == "ref"),
                                             expression)
                                ui.label(label).classes(
                                    f"{PILL} {self._pill_color(expression)} cursor-pointer").on(
                                    "click", lambda _, f=field, x=inserted: self._insert_reference(f, x)
                                ).tooltip(expression)
                    ui.button("Done", on_click=menu.close).props("dense flat no-caps color=primary")
            # The pills show the new value once the field is closed
            menu.on("hide", lambda: self._rebuild_cards())
        box.tooltip("Click to change")

    @staticmethod
    def _pill_color(text: str) -> str:
        if "inputs." in text:
            return "bg-emerald-100 text-emerald-800"
        if "steps." in text:
            return "bg-sky-100 text-sky-800"
        return "bg-amber-100 text-amber-800"  # loop item, loop index, anything else

    # --- prefilled inputs ------------------------------------------------------

    def _fill(self, base: list, names: list[str]) -> None:
        """Maps the inputs a task, tool or flow expects and the step does not
        have yet to what comes before it (prefill); flow inputs that remain
        are declared, so the step has no open ends. Says what each got,
        then rebuilds: in that order, as the rebuild deletes the menu the
        selection was made in (a message after it has nowhere to go)."""
        path = self._path_of(base)
        step = self.doc.get(base) or {}
        key = inputs_key(step)
        mapping = self.doc.get(base + [key])
        mapping = mapping if isinstance(mapping, dict) else {}
        fresh = [n for n in names if n not in mapping]
        declared = [str(f.get("name")) for f in self.doc.get(["inputs"]) or [] if isinstance(f, dict)]
        source = source_of(self.doc.get(["steps"]), path)
        prefix = f"{{{{ {source}."
        fields = [expression[len(prefix):-3] for _, expression in available_references(
            self.doc, path, {task: info[1] for task, info in self._task_info.items()})
            if source and expression.startswith(prefix)]
        filled = prefill(fresh, source, fields, declared)
        for name, expression in filled.items():
            self.doc.set(base + [key, name], expression)
        missing = undeclared_input_refs(self.doc.get(["steps"]), self.doc.get(["inputs"]))
        if missing:
            self.doc.ensure_key_before(["inputs"], [], before="steps")
            for name, kind in missing:
                self.doc.append(["inputs"], {"name": name, "type": kind})
        if filled:
            scope = scope_for(self.doc.get(["steps"]), path)
            ui.notify("Filled in: " + ", ".join(
                f"{name} ← {next((s.label for s in segments(value, scope) if s.kind == 'ref'), value)}"
                for name, value in filled.items()), color="info")
        self._changed(structural=True)

    async def _on_task_selected(self, base: list, step: dict[str, Any], task_id: str | None) -> None:
        if not self._can_edit():
            return
        self.doc.set(base + ["task_id"], task_id)
        details = await self._task_details(task_id) if task_id else None
        self._fill(base, details[0] if details else [])

    def _on_tool_selected(self, base: list, step: dict[str, Any], name: str | None) -> None:
        if not self._can_edit():
            return
        self.doc.set(base + ["tool"], name)
        info = self.tools.get(name or "")
        self._fill(base, [p.name for p in info.parameters if p.required] if info else [])

    def _on_script_selected(self, base: list, step: dict[str, Any], name: str | None) -> None:
        """An inline function's arguments are the script step's inputs."""
        if not self._can_edit():
            return
        self.doc.set(base + ["script"], name)
        self._fill(base, script_params(self.doc.body, name or ""))

    def _new_script(self, base: list) -> None:
        """A script step added from the library gets its own inline function,
        its argument named after what comes before (the repeat's item, else
        'data') and mapped to it, so the step is wired up at once; another
        function of the flow can still be chosen in the block."""
        step = self.doc.get(base) or {}
        source = source_of(self.doc.get(["steps"]), self._path_of(base)) or ""
        param = source if source.isidentifier() else "data"
        name = str(step.get("id") or "script_step")
        if name not in self._options("scripts"):
            self.doc.set_body(append_script(self.doc.body, name, [param]))
        self.doc.set(base + ["script"], name)
        self._fill(base, script_params(self.doc.body, name))

    def _on_flow_selected(self, base: list, step: dict[str, Any], flow_id: str | None) -> None:
        if not self._can_edit():
            return
        if not flow_id:
            self.doc.delete(base + ["flow_ref"])
            self._changed(structural=True)
            return
        self.doc.set(base + ["flow_ref"], flow_id)
        # A loop passes its item to the flow as the input named like the item variable
        skip = {"items", "over", "loop_over"}
        if step.get("type") == "loop":
            skip.add(str(step.get("item_var") or "item"))
        self._fill(base, [n for n in self.flows.get(flow_id, []) if n not in skip])

    @staticmethod
    def _path_of(base: list) -> StepPath:
        """['steps', 2, 'steps', 0] -> (2, 0); ['steps', 2, 'then', 0] -> (2, 'then', 0)."""
        return tuple(part for part in base[1:] if isinstance(part, int) or part in ("then", "else"))

    def _pass_on(self, parent: StepPath, index: int) -> None:
        """A block inserted before another one passes its result on: the next
        block took what the new one now takes (the previous result, or the
        repeat's item) as a whole; it takes the new block's result instead."""
        siblings = self.doc.get(list_path(parent + (index,))) or []
        if not isinstance(siblings, list) or index + 1 >= len(siblings):
            return
        new_id = str((siblings[index] or {}).get("id") or "")
        if (siblings[index] or {}).get("type") not in PASSES_ON:
            return
        following = siblings[index + 1]
        old_source = source_of(self.doc.get(["steps"]), parent + (index,))
        if not new_id or not old_source or not isinstance(following, dict):
            return
        changes = rewire(following, old_source, f"steps.{new_id}")
        following_base = doc_path(parent + (index + 1,))
        for key_path, value in changes:
            self.doc.set(following_base + key_path, value)
        if changes:
            name = following.get("name") or following.get("id")
            ui.notify(f"'{name}' now takes the result of '{new_id}' ({', '.join(k[-1] for k, _ in changes)}).",
                      color="info")
            self._changed(structural=True)

    # --- adding from the library ----------------------------------------------

    async def _pick(self, kind: str) -> str | None:
        """Asks which task or flow a new block uses, before it is added:
        without one it has no inputs to fill in (and an agent step without a
        task is not valid). None: cancelled, nothing is added."""
        if kind == "tasks":
            options = {task: self.task_labels.get(task, task) for task in self.tasks}
            title = "Which task should the agent do?"
        else:
            options = {flow: flow for flow in self._options("flows")}
            title = "Which flow?"
        with ui.dialog() as dialog, ui.card().classes("w-[480px] max-w-[95vw] p-3 gap-2"):
            ui.label(title).classes("text-sm font-bold")
            search = ui.input(placeholder="Search").props("dense outlined clearable autofocus").classes("w-full text-xs")

            @ui.refreshable
            def items() -> None:
                words = (search.value or "").lower().split()
                shown = [k for k, label in options.items() if all(w in label.lower() for w in words)]
                with ui.column().classes("w-full gap-0 max-h-96 overflow-y-auto"):
                    if not shown:
                        ui.label("Nothing found").classes("text-xs text-slate-400 p-1")
                    for key in shown[:300]:
                        ui.item(options[key], on_click=lambda _, k=key: dialog.submit(k)).props(
                            "dense clickable").classes("text-xs")

            items()
            search.on_value_change(lambda _: items.refresh())
            with ui.row().classes("w-full justify-end gap-2"):
                if kind == "tasks":
                    ui.button("New task …", icon="add", on_click=lambda: dialog.submit("__new__")).props(
                        "flat dense no-caps color=primary")
                ui.button("Cancel", on_click=lambda: dialog.submit(None)).props("flat dense no-caps")
        choice = await dialog
        dialog.delete()
        if choice == "__new__":
            choice = await create_definition(self.api_client, "tasks", self.tasks)
            if choice and choice not in self.tasks:
                self.tasks.append(choice)
                self.task_labels[choice] = choice
        return choice

    async def _add_action(self, action: Action) -> None:
        if not self._can_edit():
            return
        # Agent and flow blocks need their task or flow first (a tool comes from its own entry)
        kind = {"agent": "tasks", "flow": "flows"}.get(action.step_type)
        preset_key = {"tasks": "task_id", "flows": "flow_ref"}.get(kind or "")
        if kind and preset_key not in action.preset:
            chosen = await self._pick(kind)
            if not chosen:
                return
            action = Action(action.label, action.description, action.step_type, action.group,
                            action.icon, {**action.preset, preset_key: chosen})
        if self._target is None:
            top = self.doc.get(["steps"]) or []
            parent, index = (), len(top) if isinstance(top, list) else 0
        else:
            parent, index = self._target
        if not isinstance(self.doc.get(list_path(parent + (index,))), list):
            self.doc.set(list_path(parent + (index,)), [])
        self._insert_step(parent, index, action.step_type)
        path = parent + (index,)
        base = doc_path(path)
        step = self.doc.get(base) or {}
        if "tool" in action.preset:
            self._on_tool_selected(base, step, action.preset["tool"])
        if "task_id" in action.preset:
            await self._on_task_selected(base, step, action.preset["task_id"])
        if "flow_ref" in action.preset:
            self._on_flow_selected(base, step, action.preset["flow_ref"])
        if action.step_type == "script":
            self._new_script(base)
        self._pass_on(parent, index)
        # The next action goes after this one
        self._target = (parent, index + 1)
        self._rebuild_cards()
