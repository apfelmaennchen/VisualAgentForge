"""
Visual Agent Forge - Project selector (sidebar)
===============================================
Selects the active project; the ➕ button creates a new project or adds an
existing one by its API key. Switching reloads the page, so every view
works with the new project's API client.
"""

from __future__ import annotations

from typing import Any

from nicegui import ui

from visual_agent_forge.config import settings
from visual_agent_forge.frontend.project_workspace import ProjectWorkspace, project_slug


def render_project_selector(workspace: ProjectWorkspace, active_id: str | None) -> None:
    projects = workspace.projects()

    def switch(e: Any) -> None:
        if e.value and e.value != active_id:
            workspace.set_active(e.value)
            ui.navigate.reload()

    select = ui.select(
        options={p.id: p.name for p in projects},
        value=active_id,
        label="Project",  # short: the sidebar is only as wide as its entries
        on_change=switch,
    ).props("dense options-dense outlined bg-white").classes("w-full text-xs")
    with select.add_slot("append"):
        ui.button(icon="add_circle").props("flat round dense color=primary size=sm").tooltip(
            "New project"
        ).on("click.stop", lambda: open_project_dialog(workspace))
    active = next((p for p in projects if p.id == active_id), None)
    if active:
        select.tooltip(str(settings.PROJECTS_DIR / active.slug))


async def open_project_dialog(workspace: ProjectWorkspace) -> None:
    packs = await workspace.example_packs()
    with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 w-[420px]"):
        ui.label("Project").classes("text-sm font-bold")
        mode = ui.toggle({"new": "New project", "key": "Existing (API key)"}, value="new").props(
            "dense no-caps toggle-color=primary"
        )

        with ui.column().classes("w-full gap-1 p-0").bind_visibility_from(mode, "value", value="new"):
            name = ui.input("Name", placeholder="e.g. Client Miller").props("dense outlined autofocus").classes("w-full")
            folder = ui.label("").classes("text-[10px] font-mono text-slate-500")
            name.on_value_change(
                lambda e: folder.set_text(f"projects/{project_slug(e.value)}/" if project_slug(e.value) else "")
            )
            ui.label(
                "Comes with the agents for chat and Trico, a git repository and its own .env. "
                "Examples to add (later too: vaf examples add):"
            ).classes("text-xs text-slate-500")
            chosen: dict[str, Any] = {}
            with ui.column().classes("w-full gap-0 p-0"):
                for pack in packs:
                    chosen[pack.name] = ui.checkbox(pack.title).props("dense").tooltip(pack.description)

        with ui.column().classes("w-full gap-1 p-0").bind_visibility_from(mode, "value", value="key"):
            key = ui.input("API key", password=True, password_toggle_button=True).props(
                "dense outlined"
            ).classes("w-full")
            ui.label("For a project created elsewhere, e.g. via the REST API.").classes(
                "text-xs text-slate-500"
            )

        error = ui.label("").classes("text-xs text-rose-600")
        ui.label(f"Keys are stored in {settings.PROJECT_KEYS_JSON}.").classes("text-[10px] text-slate-400")

        async def submit() -> None:
            button.disable()
            try:
                if mode.value == "new":
                    entry, err = await workspace.create(
                        name.value, [n for n, box in chosen.items() if box.value])
                else:
                    entry, err = await workspace.connect(key.value)
            finally:
                button.enable()
            if err:
                error.set_text(err)
                return
            dialog.submit(entry)

        with ui.row().classes("w-full justify-end gap-2"):
            ui.button("Cancel", on_click=lambda: dialog.submit(None)).props("flat")
            button = ui.button("OK", on_click=submit).props("color=primary")
        name.on("keydown.enter", submit)
        key.on("keydown.enter", submit)

    entry = await dialog
    dialog.delete()
    if entry:
        ui.navigate.reload()  # the new project is active now
