"""
Visual Agent Forge - Block Editor
=================================
A second way to edit a flow, after Apple's Shortcuts: each step is a block
that reads as a sentence ("Ask zeugnis_pruefer to do zeugnis_satz_bewerten"),
references are pills with readable names instead of {{ … }}, a loop or an
"If" holds its steps indented up to an "End" line, and an action library
on the right adds steps where the blue line is.

It edits the same FrontmatterDocument as the card editor (it is one, with
other cards): saving, checking, the file view and the details of a step
(form, questions, code) are the card editor's. The flow file stays the
truth; what the blocks show is read from it.
"""

from __future__ import annotations

from typing import Any

from nicegui import ui

from visual_agent_forge.frontend.components.flow_ui.flow_blocks_model import (
    BRANCH_LABEL,
    END_LABEL,
    TYPE_COLOR,
    Action,
    library,
    scope_for,
    segments,
    sentence_parts,
)
from visual_agent_forge.frontend.components.flow_ui.flow_editor import FlowEditor
from visual_agent_forge.frontend.components.flow_ui.flow_editor_model import (
    FIELD_HINTS,
    StepPath,
    available_references,
    child_path,
    doc_path,
    inputs_key,
    list_path,
    loop_target_key,
    nested_lists,
)
from visual_agent_forge.frontend.components.flow_ui.step_card import TYPE_ICON

# Slots that name a file or a tool: chosen from a list
SELECT_SLOTS = {"agent_id": "agents", "task_id": "tasks", "tool": "tools", "flow_ref": "flows", "script": "scripts"}
# Slots written as an expression without {{ }}
BARE_SLOTS = {"condition"}
PILL = "rounded-full px-2 py-[1px] text-[11px] font-medium whitespace-nowrap"


class BlockEditor(FlowEditor):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # Where the library adds a step: (parent path, index); None = the end
        self._target: tuple[StepPath, int] | None = None
        self._query = ""
        self._details: set[str] = set()  # step ids whose details are open

    # --- layout --------------------------------------------------------------

    def _render_body(self) -> None:
        with ui.row().classes("w-full h-[calc(100vh-190px)] gap-2 no-wrap"):
            with ui.column().classes(
                "flex-1 min-w-0 h-full gap-0 border border-slate-200 rounded-lg bg-slate-100 overflow-hidden"
            ):
                with ui.column().classes("w-full flex-1 min-h-0 overflow-y-auto overflow-x-hidden gap-0"):
                    self.cards_box = ui.column().classes("w-full min-w-0 gap-1 p-3 items-stretch")
            with ui.column().classes(
                "w-72 flex-none h-full gap-2 p-2 border border-slate-200 rounded-lg bg-white overflow-hidden"
            ):
                ui.input(placeholder="Search actions", on_change=lambda e: self._search(e.value)).props(
                    "dense outlined clearable").classes("w-full text-xs").props('prepend-icon="search"')
                ui.label("Click an action to add it at the blue line.").classes("text-[11px] text-slate-500")
                with ui.column().classes("w-full flex-1 min-h-0 overflow-y-auto gap-1"):
                    self._library_view()

    @ui.refreshable
    def _library_view(self) -> None:
        for group, actions in library(self.tools, self.tasks, self._query):
            ui.label(group).classes("text-[10px] font-bold uppercase tracking-wider text-slate-400 mt-2")
            for action in actions:
                color = TYPE_COLOR.get(action.step_type, "slate")
                with ui.row().classes(
                    "w-full items-start gap-2 no-wrap p-1 rounded-md cursor-pointer hover:bg-slate-100"
                ).on("click", lambda _, a=action: self._add_action(a)):
                    ui.icon(TYPE_ICON.get(action.step_type, "add")).classes(
                        f"text-base text-white bg-{color}-500 rounded-md p-1 flex-none")
                    with ui.column().classes("gap-0 min-w-0"):
                        ui.label(action.label).classes("text-xs font-semibold text-slate-800 truncate")
                        if action.description:
                            ui.label(action.description).classes("text-[10px] text-slate-500 leading-tight")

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
            with ui.expansion("Flow: name, description, inputs, result, triggers", icon="tune").classes(
                "w-full bg-white border border-slate-200 rounded-xl text-xs"
            ).props("dense"):
                self._render_header()
            steps = self.doc.get(["steps"]) or []
            self._render_step_list(steps if isinstance(steps, list) else [], ())
        self._show_errors()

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
        """A thin line between blocks; the blue one is where an action goes."""
        target = self._is_target(parent, index)
        with ui.row().classes("w-full items-center gap-1 cursor-pointer group py-[2px]").on(
            "click", lambda _, p=parent, i=index: self._set_target(p, i)
        ):
            line = "bg-sky-500 h-[3px]" if target else "bg-transparent group-hover:bg-slate-300 h-[2px]"
            ui.element("div").classes(f"flex-1 rounded {line}")
            if target:
                ui.label("new steps go here").classes("text-[10px] font-semibold text-sky-600")
            elif last and not parent and index == 0:
                ui.label("Add the first step from the library →").classes("text-xs text-slate-500")

    def _set_target(self, parent: StepPath, index: int) -> None:
        self._target = (parent, index)
        self._rebuild_cards()

    def _render_step_card(self, step: dict[str, Any], path: StepPath, siblings: int) -> None:
        step_type = str(step.get("type", ""))
        step_id = str(step.get("id", ""))
        color = TYPE_COLOR.get(step_type, "slate")
        base = doc_path(path)
        scope = scope_for(self.doc.get(["steps"]), path)

        with ui.column().classes(
            f"w-full gap-1 rounded-xl bg-white border border-slate-200 border-l-4 border-l-{color}-500 "
            "shadow-sm px-3 py-2"
        ):
            with ui.row().classes("w-full items-center gap-2 no-wrap"):
                ui.icon(TYPE_ICON.get(step_type, "help_outline")).classes(
                    f"text-base text-white bg-{color}-500 rounded-md p-1 flex-none")
                with ui.row().classes("flex-1 min-w-0 items-center gap-x-1 gap-y-1 text-sm text-slate-800"):
                    for kind, value in sentence_parts(step_type):
                        if kind == "text":
                            ui.label(value.strip()).classes("whitespace-nowrap")
                        else:
                            self._slot(step, base, path, value, scope)
                # The step's result, as later steps see it
                ui.label(f"→ {step.get('name') or step_id}").classes(
                    f"{PILL} bg-{color}-50 text-{color}-700 border border-{color}-200 flex-none"
                ).tooltip(f"Later steps use this result as {{{{ steps.{step_id} }}}}")
                self._block_menu(path, siblings, step_id)

            self._parameters(step, base, path, scope)
            if step_id in self._details:
                with ui.column().classes("w-full gap-2 mt-1 p-2 rounded-lg bg-slate-50 border border-slate-200"):
                    self._render_card_fields(step, path, errors=False)
            self._error_labels[path] = ui.label("").classes("text-xs text-rose-600 whitespace-pre-line")

        nested = nested_lists(step)
        if nested:
            for marker, steps in nested:
                label = BRANCH_LABEL.get(marker) if marker else None
                if label:
                    ui.label(label).classes(
                        f"ml-6 text-xs font-bold text-{color}-700 bg-{color}-50 rounded-md px-2 py-1 self-start")
                with ui.column().classes(f"ml-6 gap-1 border-l-4 border-{color}-200 pl-3 w-[calc(100%-1.5rem)]"):
                    self._render_step_list(steps if isinstance(steps, list) else [], child_path(path, marker))
            ui.label(END_LABEL.get(step_type, "End")).classes(
                f"text-xs font-bold text-{color}-700 bg-{color}-50 rounded-md px-2 py-1 self-start")

    def _block_menu(self, path: StepPath, siblings: int, step_id: str) -> None:
        with ui.button(icon="more_horiz").props("flat round dense size=sm color=grey-7"):
            with ui.menu().props("dense"):
                open_details = step_id in self._details
                ui.menu_item("Hide details" if open_details else "Details (id, form, code …)",
                             on_click=lambda: self._toggle_details(step_id))
                if path[-1] > 0:
                    ui.menu_item("Move up", on_click=lambda: self._move_step(path, -1))
                if path[-1] < siblings - 1:
                    ui.menu_item("Move down", on_click=lambda: self._move_step(path, 1))
                ui.menu_item("Delete", on_click=lambda: self._delete_step(path)).classes("text-rose-600")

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
        self._value(base + [key], step.get(key), path, scope, bare=key in BARE_SLOTS,
                    placeholder=FIELD_HINTS.get(key, "").split(";")[0] or "choose")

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
            return self._set_structural(base + [key], option)

        pill = ui.label(str(value) if value else "choose").classes(
            f"{PILL} bg-{color}-100 text-{color}-800 cursor-pointer max-w-[280px] truncate"
            + ("" if value else " italic"))
        with pill, ui.menu() as menu:
            with ui.column().classes("w-80 gap-1 p-2"):
                search = ui.input(placeholder="Search").props("dense outlined clearable autofocus").classes(
                    "w-full text-xs")

                @ui.refreshable
                def items() -> None:
                    words = (search.value or "").lower().split()
                    shown = [o for o in options if all(w in o.lower() for w in words)]
                    with ui.column().classes("w-full gap-0 max-h-80 overflow-y-auto"):
                        if not shown:
                            ui.label("Nothing found").classes("text-xs text-slate-400 p-1")
                        for option in shown[:200]:
                            ui.item(option, on_click=lambda _, o=option: (menu.close(), choose(o))[1]).props(
                                "dense clickable").classes("text-xs" + (" font-bold" if option == value else ""))

                items()
                search.on_value_change(lambda _: items.refresh())

    def _value(self, path: list, value: Any, step_path: StepPath, scope: Any, bare: bool = False,
               placeholder: str = "choose") -> None:
        """A value as text and pills; a click opens the field to edit it,
        with the references the step may use one click away."""
        with ui.row().classes(
            "items-center gap-1 cursor-pointer rounded-md px-1 hover:bg-slate-100 min-w-[40px]"
        ) as box:
            parts = segments(value, scope, bare=bare)
            if not parts:
                ui.label(placeholder).classes("text-xs italic text-slate-400")
            for part in parts:
                if part.kind == "ref":
                    ui.label(part.label).classes(f"{PILL} {self._pill_color(part.text)}").tooltip(part.text)
                elif part.text.strip():
                    ui.label(part.text.strip()).classes("text-xs text-slate-700 whitespace-pre-wrap")
            with ui.menu().props("anchor='bottom left' self='top left'") as menu:
                with ui.column().classes("w-[460px] gap-2 p-3"):
                    field = ui.textarea(value="" if value is None else str(value)).props(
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
        box.tooltip("Click to edit")

    @staticmethod
    def _pill_color(text: str) -> str:
        if "inputs." in text:
            return "bg-emerald-100 text-emerald-800"
        if "steps." in text:
            return "bg-sky-100 text-sky-800"
        return "bg-amber-100 text-amber-800"  # loop item, loop index, anything else

    def _parameters(self, step: dict[str, Any], base: list, path: StepPath, scope: Any) -> None:
        """The step's inputs as 'name: value' lines (what a task, tool or
        script gets), and for a review what it shows."""
        rows: list[tuple[str, list]] = []
        if step.get("type") == "hitl" and step.get("show") is not None:
            rows.append(("shows", base + ["show"]))
        key = inputs_key(step)
        mapping = step.get(key)
        if isinstance(mapping, dict):
            rows += [(str(name), base + [key, name]) for name in mapping]
        if not rows and step.get("type") not in ("agent", "tool", "script", "flow"):
            return
        with ui.column().classes("w-full gap-0 pl-9"):
            for name, value_path in rows:
                with ui.row().classes("w-full items-center gap-2 no-wrap"):
                    ui.label(name).classes("text-[11px] text-slate-500 w-32 flex-none truncate font-mono")
                    self._value(value_path, self.doc.get(value_path), path, scope)
                    if value_path[-2] == key:
                        ui.button(icon="close", on_click=lambda p=value_path: self._set_structural(p, None)).props(
                            "flat round dense size=xs color=grey-6").tooltip("Remove this input")
            if step.get("type") in ("agent", "tool", "script", "flow"):
                ui.label("+ input").classes("text-[11px] text-sky-600 cursor-pointer self-start").on(
                    "click", lambda: self._add_input(base + [key], mapping if isinstance(mapping, dict) else {}))

    # --- adding from the library ----------------------------------------------

    async def _add_action(self, action: Action) -> None:
        if not self._can_edit():
            return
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
        # The next action goes after this one
        self._target = (parent, index + 1)
        self._rebuild_cards()
