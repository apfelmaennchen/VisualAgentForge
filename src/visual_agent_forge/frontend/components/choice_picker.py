"""
Visual Agent Forge - Choice picker
==================================
The dialog behind the agent inspector's tool and skill pickers: every
choice grouped, with a one-line summary and badges; expanded, its details.
A filter narrows the list, the checkboxes choose, "All (*)" stands for
every choice, also ones added later. The concrete pickers (tool_picker.py,
skill_picker.py) only turn their API infos into PickItems.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from nicegui import ui

ALL = "*"


@dataclass
class Badge:
    text: str
    color: str = "grey-6"
    tooltip: str = ""


@dataclass
class PickItem:
    name: str
    group: str
    summary: str
    # Words the filter looks at besides name, summary and group
    search_text: str = ""
    badges: list[Badge] = field(default_factory=list)
    # Draws the expanded details (inside a column); None: no details button
    details: Callable[[], None] | None = None


def group(items: Iterable[PickItem]) -> dict[str, list[PickItem]]:
    """By group, in the order the items come (the API's order)."""
    grouped: dict[str, list[PickItem]] = {}
    for item in items:
        grouped.setdefault(item.group or "Other", []).append(item)
    return grouped


def matches(item: PickItem, query: str) -> bool:
    words = (query or "").lower().split()
    text = f"{item.name} {item.summary} {item.group} {item.search_text}".lower()
    return all(word in text for word in words)


def normalize(selected: Iterable[str], names: list[str]) -> list[str]:
    """The field's value: ['*'] for all, else the chosen ones in the list's
    order; names that are not choices (typos, removed ones) stay so the file
    is not changed unasked."""
    chosen = list(selected)
    if ALL in chosen:
        return [ALL]
    known = [n for n in names if n in chosen]
    return known + [n for n in chosen if n not in names]


def first_sentence(text: str, limit: int = 140) -> str:
    text = " ".join((text or "").split())
    end = text.find(". ")
    sentence = text[: end + 1] if 0 <= end < limit else text
    return sentence if len(sentence) <= limit else sentence[: limit - 1] + "…"


class ChoicePicker:
    def __init__(
        self,
        items: list[PickItem],
        *,
        title: str,
        icon: str,
        noun: str,
        hint: str,
        filter_placeholder: str,
    ):
        self.items = items
        self.names = [i.name for i in items]
        self.title = title
        self.icon = icon
        self.noun = noun  # "tools", "skills"
        self.hint = hint
        self.filter_placeholder = filter_placeholder

    async def open(self, current: list[str] | str | None) -> list[str] | None:
        """Shows the dialog; returns the new selection, None if cancelled."""
        if isinstance(current, str):
            current = [current]
        selected: set[str] = set(current or [])
        boxes: dict[str, ui.checkbox] = {}
        rows: dict[str, ui.element] = {}
        sections: dict[str, ui.element] = {}
        grouped = group(self.items)

        def sync_all() -> None:
            everything = ALL in selected
            for name, box in boxes.items():
                box.set_value(everything or name in selected)
                box.set_enabled(not everything)

        def toggle(name: str, value: bool) -> None:
            if ALL in selected:
                return
            (selected.add if value else selected.discard)(name)
            count_label.set_text(summary())

        def toggle_all(value: bool) -> None:
            (selected.add if value else selected.discard)(ALL)
            sync_all()
            count_label.set_text(summary())

        def toggle_group(items: list[PickItem], value: bool) -> None:
            if ALL in selected:
                return
            for item in items:
                (selected.add if value else selected.discard)(item.name)
                boxes[item.name].set_value(value)
            count_label.set_text(summary())

        def summary() -> str:
            if ALL in selected:
                return f"All {len(self.names)} {self.noun}, also ones added later"
            return f"{len([n for n in selected if n in self.names])} of {len(self.names)} {self.noun}"

        def apply_filter(query: str) -> None:
            for name, items in grouped.items():
                visible = 0
                for item in items:
                    shown = matches(item, query)
                    rows[item.name].set_visibility(shown)
                    visible += shown
                sections[name].set_visibility(visible > 0)

        with ui.dialog().props("maximized=false") as dialog, ui.card().classes(
            "p-4 gap-3 w-[760px] max-w-full h-[85vh] flex flex-col no-wrap"
        ):
            with ui.row().classes("w-full items-center gap-2 no-wrap flex-none"):
                ui.icon(self.icon, color="primary").classes("text-xl")
                ui.label(self.title).classes("text-sm font-bold flex-1")
                count_label = ui.label(summary()).classes("text-xs text-slate-500")
            with ui.row().classes("w-full items-center gap-3 no-wrap flex-none"):
                ui.input(placeholder=self.filter_placeholder, on_change=lambda e: apply_filter(e.value)) \
                    .props("dense outlined clearable autofocus").classes("flex-1")
                ui.checkbox(f"All {self.noun} (*)", value=ALL in selected, on_change=lambda e: toggle_all(e.value)) \
                    .tooltip(f"{self.noun}: [\"*\"] — every one, also ones added later")
            if self.hint:
                ui.label(self.hint).classes("text-xs text-slate-500 flex-none")

            with ui.column().classes("w-full flex-1 overflow-y-auto gap-3 no-wrap"):
                if not self.items:
                    ui.label(f"No {self.noun} yet.").classes("text-xs text-slate-500")
                for name, items in grouped.items():
                    with ui.column().classes("w-full gap-0") as section:
                        sections[name] = section
                        with ui.row().classes("w-full items-center gap-2 border-b border-slate-200 pb-1"):
                            ui.label(name.upper()).classes("text-xs font-bold text-slate-600 flex-1")
                            ui.button("all", on_click=lambda i=items: toggle_group(i, True)).props(
                                "flat dense no-caps size=sm color=primary"
                            )
                            ui.button("none", on_click=lambda i=items: toggle_group(i, False)).props(
                                "flat dense no-caps size=sm color=grey-7"
                            )
                        for item in items:
                            rows[item.name] = self._row(item, boxes, toggle)
            with ui.row().classes("w-full justify-end gap-2 flex-none"):
                ui.button("Cancel", on_click=lambda: dialog.submit(None)).props("flat")
                ui.button("Apply", icon="check", on_click=lambda: dialog.submit(True)).props("color=primary")

        sync_all()
        result = await dialog
        dialog.delete()
        if result is None:
            return None
        return normalize(selected, self.names)

    @staticmethod
    def _row(item: PickItem, boxes: dict, toggle) -> ui.element:
        with ui.column().classes("w-full gap-0 border-b border-slate-100") as row:
            with ui.row().classes("w-full items-start gap-2 no-wrap py-1"):
                boxes[item.name] = ui.checkbox(on_change=lambda e, n=item.name: toggle(n, e.value)).props("dense")
                with ui.column().classes("gap-0 flex-1 min-w-0"):
                    with ui.row().classes("items-center gap-2"):
                        ui.label(item.name).classes("text-sm font-mono text-slate-800")
                        for badge in item.badges:
                            b = ui.badge(badge.text, color=badge.color).props("outline")
                            if badge.tooltip:
                                b.tooltip(badge.tooltip)
                    ui.label(item.summary).classes("text-xs text-slate-600")
                if item.details is None:
                    return row
                details = ui.button(icon="info_outline").props("flat round dense size=sm color=primary") \
                    .classes("flex-none").tooltip("Details")
            detail_box = ui.column().classes("w-full gap-1 pl-8 pb-2")
            detail_box.set_visibility(False)
            with detail_box:
                item.details()
            details.on("click", lambda b=detail_box: b.set_visibility(not b.visible))
        return row
