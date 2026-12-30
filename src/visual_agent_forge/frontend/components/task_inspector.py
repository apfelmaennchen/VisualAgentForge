"""
Visual Agent Forge - Task Inspector
===================================
Shows and edits a tasks/*.md file in the right-side inspector panel (same
card as the agent inspector: form fields on top, the file below). Warns about
template variables that are used in the prompt but not declared.
"""

from __future__ import annotations

import re
from typing import Any

from nicegui import ui

from visual_agent_forge.frontend.components.definition_files import (
    flows_of,
    usage_badge,
    builtin_badge,
    builtin_state,
    definition_path,
    delete_button,
    delete_definition,
    notify_changed,
)
from visual_agent_forge.frontend.components.frontmatter_document import (
    FrontmatterDocument,
    FrontmatterError,
)

OUTPUT_FORMATS = ["text", "json", "yaml", "markdown", "csv", "xml"]
_TEMPLATE_VAR = re.compile(r"\{\{\s*([A-Za-z_]\w*)")


def undeclared_variables(task_text: str) -> list[str]:
    """Variables used as {{ var }} in the prompt but missing in input_variables."""
    try:
        doc = FrontmatterDocument(task_text)
    except FrontmatterError:
        return []
    declared = {str(v) for v in (doc.get(["input_variables"]) or [])}
    used: list[str] = []
    for name in _TEMPLATE_VAR.findall(doc.body):
        if name not in declared and name not in used:
            used.append(name)
    return used


class TaskInspectorEditor:
    def __init__(self, container: ui.column, api_client: Any, card_cls: Any):
        self.container = container
        self.api_client = api_client
        self.card_cls = card_cls
        self.current_task_id: str | None = None
        self.card: Any = None
        self._hint: ui.label | None = None
        self._notes: ui.label | None = None
        self.exists = False
        # Build a flow's tasks ship with VAF; a saved one is the project's copy
        self.builtin = self.copy = False

    def text_of(self, task_id: str) -> str | None:
        """The text shown for `task_id`, with unsaved edits; None if the
        inspector shows something else (also after another inspector replaced it)."""
        if self.card is None or getattr(self.card, "is_deleted", False) or self.current_task_id != task_id:
            return None
        return self.card.get_full_content()

    async def render(self, task_id: str, content: str | None = None) -> None:
        """Opens tasks/<task_id>.md; `content` (a task file taken over from a
        chat answer) replaces its text without saving it, also for a task
        that does not exist yet."""
        self.current_task_id = task_id
        self.container.clear()
        # Tasks may sit in sub-folders of tasks/; the id is the file name
        filename = await definition_path(self.api_client, "tasks", task_id)

        saved, err = await self.api_client.files.download_as_text("tasks", filename)
        # A built-in task (Build a flow's) reads from VAF until saving makes a project copy
        self.builtin, self.copy = await builtin_state(self.api_client, "tasks", task_id)
        self.exists = not err and saved is not None and (not self.builtin or self.copy)
        if content is None:
            content = saved
        self._used_in = await flows_of(self.api_client, "tasks", task_id)
        with self.container:
            self._render_header(filename)
            if content is None:
                ui.label(f"Cannot open tasks/{filename}: {err}").classes("text-xs text-rose-600")
                return
            notes = []
            if content is not saved:
                notes.append("Taken over (from a chat or a build), not saved yet.")
            if self.builtin and not self.copy:
                notes.append("Built into VAF: saving creates a project copy that replaces it.")
            elif not self.exists:
                notes.append(f"New task: saving creates tasks/{filename}.")
            self._notes = None
            if notes:
                self._notes = ui.label(" ".join(notes)).classes(
                    "w-full text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-md p-2 mb-2"
                )

            fields = [
                {"key": "name", "label": "Task name", "type": "text"},
                {"key": "output_format", "label": "Output format", "type": "select",
                 "options": OUTPUT_FORMATS},
                {"key": "input_variables", "label": "Input variables", "type": "select",
                 "multiple": True, "options": [], "new_value_mode": "add-unique"},
                {"key": "description", "label": "Description", "type": "text"},
            ]
            self.card = self.card_cls(fields=fields, initial_content=content or "",
                                      on_change=self._update_hint)
            # existing variables must be selectable options of the tag input
            variables = FrontmatterDocument(content or "").get(["input_variables"]) or []
            self.card.set_field_options("input_variables", [str(v) for v in variables])
            # The value was set before these options existed and got dropped
            self.card.inputs["input_variables"].set_value([str(v) for v in variables])
            self._hint = ui.label("").classes("text-xs text-amber-700")
            self._update_hint(content or "")

    def _update_hint(self, text: str) -> None:
        if not self._hint:
            return
        missing = undeclared_variables(text)
        self._hint.set_text(
            f"Used in the prompt but not declared: {', '.join(missing)}" if missing else ""
        )

    def _render_header(self, filename: str) -> None:
        with ui.row().classes(
            "w-full items-center justify-between pb-2 mb-3 border-b border-slate-200 flex-none h-[42px]"
        ):
            with ui.row().classes("items-center gap-2"):
                ui.label("TASK").classes("text-xs font-bold text-slate-400 tracking-wider")
                ui.label(f"tasks/{filename}").classes("text-[10px] font-mono text-slate-400")
                usage_badge(getattr(self, "_used_in", None))
                if self.builtin:
                    builtin_badge(self.copy, "task")
            with ui.row().classes("items-center gap-1"):
                ui.button("Save", icon="save", on_click=lambda: self.save(filename)).props(
                    "dense flat color=primary"
                ).classes("text-xs font-semibold")
                if self.exists:
                    delete_button(self.delete, "Reset to built-in: delete the project copy"
                                  if self.copy else "Delete this task")
                ui.button(icon="close", on_click=lambda: self.container.set_visibility(False)).props(
                    "flat round dense color=grey-7"
                ).tooltip("Close panel")

    async def delete(self) -> None:
        if self.current_task_id and await delete_definition(
            self.api_client, "tasks", self.current_task_id
        ):
            if self.copy:
                await self.render(self.current_task_id)  # the built-in task is back
                return
            self.card = None
            self.container.clear()
            self.container.set_visibility(False)

    async def save(self, filename: str) -> None:
        if not self.card or self.card.blocks_save():
            return
        _, err = await self.api_client.files.save_file_content(
            "tasks", filename, self.card.get_full_content()
        )
        if err:
            ui.notify(f"Error saving {filename}: {err}", type="negative")
        else:
            ui.notify(f"Saved tasks/{filename}", type="positive")
            if self._notes is not None:
                self._notes.set_visibility(False)  # saved: no longer "not saved yet"
            created = not self.exists
            self.exists = True
            self.copy = self.builtin
            # e.g. the Tasks view rebuilds its form for changed inputs
            notify_changed("tasks", filename.removesuffix(".md"), "created" if created else "saved")
