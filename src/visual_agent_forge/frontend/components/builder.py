"""
Visual Agent Forge - The builder agent
======================================
`vaf_builder` writes agents, tasks and skills (it preloads the three
authoring skills). The Agents, Tasks and Skills views offer it: the Skills
view talks to it by default, the others switch to it with ✎. Its file is
copied from the project template when a project does not have it yet, so it
uses the default model until the user changes it (or picks their own
builder agent in the selectors).
"""

from __future__ import annotations

from typing import Any

from nicegui import ui

from visual_agent_forge.config import settings

BUILDER = "vaf_builder"


async def ensure_builder(api_client: Any) -> None:
    agents, err = await api_client.agents.fetch_available()
    if err or BUILDER in (agents or []):
        return
    template = settings.TEMPLATES_DIR / "agents" / f"{BUILDER}.md"
    _, save_err = await api_client.files.save_file_content(
        "agents", f"{BUILDER}.md", template.read_text(encoding="utf-8")
    )
    if save_err:
        ui.notify(f"Could not create agents/{BUILDER}.md: {save_err}", color="negative")
    else:
        ui.notify(f"Created agents/{BUILDER}.md (writes agents, tasks and skills; change its model there).",
                  color="info")


def builder_toggle(on_click: Any) -> ui.button:
    """✎ next to an agent selector: chat with the builder, and back."""
    return ui.button(icon="edit_note", on_click=on_click).props(
        "flat round dense color=grey-7"
    ).classes("flex-none")


def show_toggle(button: ui.button | None, active: bool, back_to: str) -> None:
    if button is None:
        return
    button.props(f"color={'primary' if active else 'grey-7'}")
    button.tooltip(
        f"Chat with {BUILDER}: it writes the file, → … inspector takes it over. Click again for {back_to}."
        if active else f"Write with {BUILDER}: chat messages go to the builder agent"
    )
