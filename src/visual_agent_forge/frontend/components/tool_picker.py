"""
Visual Agent Forge - Tool picker
================================
The agent inspector's help for the `tools:` field: every tool grouped by
category with what it does, whether it asks for approval and which project
settings it needs; expanded, its full description and parameters (the same
facts as docs/reference/tools.md, from GET /api/v1/tools). The checkboxes
choose the agent's tools.
"""

from __future__ import annotations

from collections.abc import Iterable

from nicegui import ui

from visual_agent_forge.schemas.tools import ToolInfo

ALL = "*"


def group(infos: Iterable[ToolInfo]) -> dict[str, list[ToolInfo]]:
    """By category label, in the order the API returns them (category order)."""
    grouped: dict[str, list[ToolInfo]] = {}
    for info in infos:
        grouped.setdefault(info.category_label or "Other", []).append(info)
    return grouped


def matches(info: ToolInfo, query: str) -> bool:
    words = (query or "").lower().split()
    text = f"{info.name} {info.description} {info.category_label}".lower()
    return all(word in text for word in words)


def normalize(selected: Iterable[str], names: list[str]) -> list[str]:
    """The field's value: ['*'] for all tools, else the chosen ones in the
    tools' order; names that are not tools (typos, removed tools) stay so
    the file is not changed unasked."""
    chosen = list(selected)
    if ALL in chosen:
        return [ALL]
    known = [n for n in names if n in chosen]
    return known + [n for n in chosen if n not in names]


class ToolPicker:
    def __init__(self, infos: list[ToolInfo]):
        self.infos = infos
        self.names = [i.name for i in infos]

    async def open(self, current: list[str] | str | None) -> list[str] | None:
        """Shows the dialog; returns the new selection, None if cancelled."""
        if isinstance(current, str):
            current = [current]
        selected: set[str] = set(current or [])
        boxes: dict[str, ui.checkbox] = {}
        rows: dict[str, ui.element] = {}
        sections: dict[str, ui.element] = {}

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

        def toggle_category(tools: list[ToolInfo], value: bool) -> None:
            if ALL in selected:
                return
            for info in tools:
                (selected.add if value else selected.discard)(info.name)
                boxes[info.name].set_value(value)
            count_label.set_text(summary())

        def summary() -> str:
            if ALL in selected:
                return f"All {len(self.names)} tools, also ones added later"
            return f"{len([n for n in selected if n in self.names])} of {len(self.names)} tools"

        def apply_filter(query: str) -> None:
            for category, tools in group(self.infos).items():
                visible = 0
                for info in tools:
                    shown = matches(info, query)
                    rows[info.name].set_visibility(shown)
                    visible += shown
                sections[category].set_visibility(visible > 0)

        with ui.dialog().props("maximized=false") as dialog, ui.card().classes(
            "p-4 gap-3 w-[760px] max-w-full h-[85vh] flex flex-col no-wrap"
        ):
            with ui.row().classes("w-full items-center gap-2 no-wrap flex-none"):
                ui.icon("handyman", color="primary").classes("text-xl")
                ui.label("Tools of this agent").classes("text-sm font-bold flex-1")
                count_label = ui.label(summary()).classes("text-xs text-slate-500")
            with ui.row().classes("w-full items-center gap-3 no-wrap flex-none"):
                ui.input(placeholder="Filter, e.g. 'mail', 'pdf', 'approval'", on_change=lambda e: apply_filter(e.value)) \
                    .props("dense outlined clearable autofocus").classes("flex-1")
                ui.checkbox("All tools (*)", value=ALL in selected, on_change=lambda e: toggle_all(e.value)) \
                    .tooltip("tools: [\"*\"] — every tool, also tools added in later versions")
            ui.label(
                "Give an agent only what its job needs: fewer tools make small models choose "
                "better and limit what a prompt injection could do. Tools marked 'approval' "
                "wait for your OK."
            ).classes("text-xs text-slate-500 flex-none")

            with ui.column().classes("w-full flex-1 overflow-y-auto gap-3 no-wrap"):
                for category, tools in group(self.infos).items():
                    with ui.column().classes("w-full gap-0") as section:
                        sections[category] = section
                        with ui.row().classes("w-full items-center gap-2 border-b border-slate-200 pb-1"):
                            ui.label(category.upper()).classes("text-xs font-bold text-slate-600 flex-1")
                            ui.button("all", on_click=lambda t=tools: toggle_category(t, True)).props(
                                "flat dense no-caps size=sm color=primary"
                            )
                            ui.button("none", on_click=lambda t=tools: toggle_category(t, False)).props(
                                "flat dense no-caps size=sm color=grey-7"
                            )
                        for info in tools:
                            rows[info.name] = self._tool_row(info, boxes, toggle)
            with ui.row().classes("w-full justify-end gap-2 flex-none"):
                ui.button("Cancel", on_click=lambda: dialog.submit(None)).props("flat")
                ui.button("Apply", icon="check", on_click=lambda: dialog.submit(True)).props("color=primary")

        sync_all()
        result = await dialog
        dialog.delete()
        if result is None:
            return None
        return normalize(selected, self.names)

    def _tool_row(self, info: ToolInfo, boxes: dict, toggle) -> ui.element:
        with ui.column().classes("w-full gap-0 border-b border-slate-100") as row:
            with ui.row().classes("w-full items-start gap-2 no-wrap py-1"):
                boxes[info.name] = ui.checkbox(on_change=lambda e, n=info.name: toggle(n, e.value)).props("dense")
                with ui.column().classes("gap-0 flex-1 min-w-0"):
                    with ui.row().classes("items-center gap-2"):
                        ui.label(info.name).classes("text-sm font-mono text-slate-800")
                        if info.approval:
                            ui.badge("approval", color="warning").props("outline").tooltip(
                                f"Waits for your approval: {info.approval}"
                            )
                        if info.settings:
                            ui.badge("needs settings", color="grey-6").props("outline").tooltip(
                                "Project .env: " + ", ".join(info.settings)
                            )
                    ui.label(info.summary).classes("text-xs text-slate-600")
                details = ui.button(icon="info_outline").props("flat round dense size=sm color=primary") \
                    .classes("flex-none").tooltip("Description and parameters")
            detail_box = ui.column().classes("w-full gap-1 pl-8 pb-2")
            detail_box.set_visibility(False)
            with detail_box:
                ui.label(info.description).classes("text-xs text-slate-700 whitespace-pre-wrap")
                facts = []
                if info.approval:
                    facts.append(f"Approval: {info.approval}")
                if info.settings:
                    facts.append("Settings: " + ", ".join(info.settings))
                if facts:
                    ui.label(" · ".join(facts)).classes("text-xs text-amber-800")
                if info.parameters:
                    ui.table(
                        columns=[
                            {"name": "name", "label": "Parameter", "field": "name", "align": "left"},
                            {"name": "type", "label": "Type", "field": "type", "align": "left"},
                            {"name": "req", "label": "Required", "field": "req", "align": "left"},
                            {"name": "desc", "label": "Description", "field": "desc", "align": "left"},
                        ],
                        rows=[
                            {"name": p.name, "type": p.type, "req": "yes" if p.required else "",
                             "desc": p.description}
                            for p in info.parameters
                        ],
                        row_key="name",
                    ).props("dense flat wrap-cells").classes("w-full text-xs")
            details.on("click", lambda b=detail_box: b.set_visibility(not b.visible))
        return row
