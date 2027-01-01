"""
Visual Agent Forge - Checklist form field
=========================================
A review's 'checklist' field: one row per item with a tick box and its
label (Markdown: a title as a link, a kind, a reason), All and None above.
The person ticks in the rows themselves instead of matching a table against
a list of URLs below it.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from typing import Any

from nicegui import ui

from visual_agent_forge.schemas.forms import checklist_items, checklist_ticked


_NEW_TAB = """(e) => {
  const a = e.target.closest('a[href]');
  if (a) { e.preventDefault(); window.open(a.href, '_blank', 'noopener'); }
}"""


class ChecklistField:
    def __init__(self, label: str, items: Any, ticked: Any) -> None:
        self._items = checklist_items(items)
        first = set(checklist_ticked(ticked))
        self._boxes: list[tuple[str, Any]] = []
        with ui.column().classes("w-full gap-0"):
            with ui.row().classes("w-full items-center gap-2"):
                ui.label(label).classes("text-xs text-slate-600")
                self._count = ui.label().classes("text-[11px] text-slate-500")
                ui.button("All", on_click=lambda: self._set_all(True)).props("flat dense no-caps size=sm color=primary")
                ui.button("None", on_click=lambda: self._set_all(False)).props("flat dense no-caps size=sm color=primary")
            rows = ui.column().classes("w-full gap-0 border border-slate-200 rounded bg-white max-h-[60vh] overflow-auto")
            # A link in a label opens a new tab: leaving the page would lose
            # the ticks (the sanitizer drops target="_blank" from Markdown)
            rows.on("click", js_handler=_NEW_TAB)
            with rows:
                for index, (value, text) in enumerate(self._items):
                    stripe = " bg-slate-50" if index % 2 else ""
                    with ui.row().classes(f"w-full items-start gap-1 no-wrap px-1 py-0.5{stripe}"):
                        box = ui.checkbox(value=value in first, on_change=lambda _: self._counted()).props("dense")
                        ui.markdown(text).classes("text-xs grow min-w-0 break-words [&_p]:m-0")
                    self._boxes.append((value, box))
        self._counted()

    def _set_all(self, on: bool) -> None:
        for _, box in self._boxes:
            box.value = on
        self._counted()

    def _counted(self) -> None:
        self._count.text = f"{sum(1 for _, box in self._boxes if box.value)} of {len(self._boxes)} ticked"

    @property
    def value(self) -> list[str]:
        return [value for value, box in self._boxes if box.value]
