"""
Visual Agent Forge - Tool picker
================================
The agent inspector's help for the `tools:` field: every tool grouped by
category with what it does, whether it asks for approval and which project
settings it needs; expanded, its full description and parameters (the same
facts as docs/reference/tools.md, from GET /api/v1/tools). The dialog itself
is the shared ChoicePicker.
"""

from __future__ import annotations

from nicegui import ui

from visual_agent_forge.frontend.components.choice_picker import ALL, Badge, ChoicePicker, PickItem
from visual_agent_forge.schemas.tools import ToolInfo

__all__ = ["ALL", "ToolPicker", "tool_item"]


def tool_item(info: ToolInfo) -> PickItem:
    badges = []
    if info.approval:
        badges.append(Badge("approval", "warning", f"Waits for your approval: {info.approval}"))
    if info.external_content:
        badges.append(Badge("outside content", "brown-5",
                            "Brings text from outside (files, web, mail, search, other agents): the model reads "
                            "it framed as data, not instructions"))
    if info.settings:
        badges.append(Badge("needs settings", "grey-6", "Project .env: " + ", ".join(info.settings)))
    if info.prompt_tokens:
        badges.append(Badge(f"≈ {info.prompt_tokens:,} tok", "blue-grey-4",
                            "Its description is in every call of an agent that has it: about this many tokens "
                            "(estimated from length; models render tools differently, the inspector measures)"))
    return PickItem(
        name=info.name,
        group=info.category_label or "Other",
        summary=info.summary,
        search_text=info.description,
        badges=badges,
        details=lambda: _details(info),
    )


def _details(info: ToolInfo) -> None:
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
                {"name": p.name, "type": p.type, "req": "yes" if p.required else "", "desc": p.description}
                for p in info.parameters
            ],
            row_key="name",
        ).props("dense flat wrap-cells").classes("w-full text-xs")


class ToolPicker(ChoicePicker):
    def __init__(self, infos: list[ToolInfo]):
        super().__init__(
            [tool_item(i) for i in infos],
            title="Tools of this agent",
            icon="handyman",
            noun="tools",
            hint="Give an agent only what its job needs: fewer tools make small models choose "
            "better and limit what a prompt injection could do. Tools marked 'approval' "
            "wait for your OK.",
            filter_placeholder="Filter, e.g. 'mail', 'pdf', 'approval'",
        )
