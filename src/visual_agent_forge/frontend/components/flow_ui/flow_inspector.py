"""
Visual Agent Forge - Flow Inspector
===================================
Shows a flows/*.md file in the right-side inspector panel, like the agent
and task inspectors: fields only for what is chosen (the result step, the
session history), the complete file below; name and description are
typed in the file, where long text fits.

When the flow is open in the editor, the inspector is a second view of the
editor's document: edits go both ways immediately and Save saves the
editor. Otherwise it edits the file on disk directly.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from nicegui import ui

from visual_agent_forge.frontend.components.definition_files import delete_button
from visual_agent_forge.frontend.components.definition_text import frontmatter_at
from visual_agent_forge.frontend.components.flow_ui.flow_editor_model import FIELD_HINTS

# Only choices get a field: a text field above an editor with the same
# text was a second, narrower place to type it (and a long description did
# not fit). The result is one of the top-level steps.
def flow_fields(text: str) -> list[dict[str, Any]]:
    return [
        {"key": "output", "label": "Result (output)", "type": "select", "options": top_level_steps(text),
         "new_value_mode": "add-unique"},
        {"key": "session_history", "label": "Expose session history by default", "type": "checkbox"},
    ]


def top_level_steps(text: str) -> list[str]:
    """The ids of the flow's top-level steps: what `output` may name."""
    found = frontmatter_at((text or "").splitlines(), 0)
    steps = (found[0].get("steps") if found else None) or []
    return [str(s["id"]) for s in steps if isinstance(s, dict) and s.get("id")]


class FlowInspector:
    def __init__(
        self,
        container: ui.column,
        card_cls: Any,
        file_name: str,
        text: str,
        on_change: Callable[[str], None],
        on_save: Callable[[str], Awaitable[None]],
        linked_to_editor: bool,
        on_delete: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self.container = container
        self.file_name = file_name
        self._on_change = on_change
        self._on_save = on_save
        self._pushing = False

        container.clear()
        with container:
            with ui.row().classes(
                "w-full items-center justify-between pb-2 mb-3 border-b border-slate-200 flex-none h-[42px]"
            ):
                with ui.row().classes("items-center gap-2"):
                    ui.label("FLOW").classes("text-xs font-bold text-slate-400 tracking-wider")
                    ui.label(f"flows/{file_name}").classes("text-[10px] font-mono text-slate-400")
                with ui.row().classes("items-center gap-1"):
                    ui.button("Save", icon="save", on_click=self._save).props(
                        "dense flat color=primary"
                    ).classes("text-xs font-semibold").tooltip("Save flow")
                    if on_delete:
                        delete_button(on_delete, "Delete this flow")
                    ui.button(
                        icon="close", on_click=lambda: container.set_visibility(False)
                    ).props("flat round dense color=grey-7").tooltip("Close panel")
            if linked_to_editor:
                ui.label(
                    "Linked to the flow editor: changes show up in the cards right away."
                ).classes("text-[10px] text-slate-400 -mt-2 mb-1")
            self.card = card_cls(fields=flow_fields(text), initial_content=text, on_change=self._changed,
                                 editor_height="h-[calc(100vh-270px)]")
            hints = {"output": "flow_output", "session_history": "session_history"}
            for key, hint in hints.items():
                if key in self.card.inputs:
                    self.card.inputs[key].tooltip(FIELD_HINTS[hint])

    @property
    def alive(self) -> bool:
        return not self.card.is_deleted

    def _changed(self, text: str) -> None:
        self._refresh_steps(text)
        if not self._pushing:
            self._on_change(text)

    def _refresh_steps(self, text: str) -> None:
        """A step added or renamed in the file: the result's choices follow."""
        select = self.card.inputs.get("output") if hasattr(self, "card") else None
        if select is not None:
            options = top_level_steps(text)
            if select.value and select.value not in options:
                options.append(select.value)
            select.set_options(options, value=select.value)

    def set_text(self, text: str) -> None:
        """Update from the editor (no echo back to it)."""
        if self.alive and text != self.card.get_full_content():
            self._pushing = True
            try:
                self.card.set_content(text)
                self._refresh_steps(text)
            finally:
                self._pushing = False

    async def _save(self) -> None:
        await self._on_save(self.card.get_full_content())
