"""
Visual Agent Forge - Skill Inspector
====================================
Shows and edits a skill's SKILL.md in the inspector column (form fields on
top, the file below), like the agent and task inspectors. It opens a saved
skill, a built-in one (saved as a project copy, which then replaces it) or
a SKILL.md taken over from a chat answer ("→ Skill inspector"): that text
replaces the form completely and is written only when the user saves.

Finding a SKILL.md in an answer: definition_text.py.
"""

from __future__ import annotations

from typing import Any

from nicegui import ui

from visual_agent_forge.frontend.components.definition_files import definition_slug, notify_changed, with_definition
from visual_agent_forge.frontend.components.definition_text import (
    extract_definition,
    frontmatter_at,
    name_of,
)
from visual_agent_forge.frontend.components.tool_picker import ALL, ToolPicker

def extract_skill_md(text: str) -> str | None:
    """The first SKILL.md in a chat answer, or None."""
    found = extract_definition(text)
    return found[1] if found and found[0] == "skill" else None


def skill_name_of(skill_md: str) -> str:
    return name_of(skill_md)


def _frontmatter(lines: list[str], start: int) -> tuple[dict[str, Any], int] | None:
    return frontmatter_at(lines, start)


def unknown_tools(tools: list[str], known: list[str]) -> list[str]:
    return [t for t in tools if t != ALL and t not in known]


def skill_title(name: str) -> str:
    return f"The current SKILL.md of '{name}'"


def with_skill(prompt: str, name: str, skill_md: str) -> str:
    """The prompt with the skill appended, for a review by the assistant."""
    return with_definition(prompt, skill_title(name), skill_md)


def new_skill_text(name: str) -> str:
    return (
        "---\n"
        f"name: {definition_slug(name)}\n"
        "description: >-\n"
        "  What the skill does and when an agent should load it.\n"
        "version: \"1.0.0\"\n"
        "tags: []\n"
        "tools: []\n"
        "---\n"
        f"# {name.strip()}\n\n"
        "1. The steps the agent follows.\n"
    )


class SkillInspectorEditor:
    def __init__(self, container: ui.column, api_client: Any, card_cls: Any):
        self.container = container
        self.api_client = api_client
        self.card_cls = card_cls
        self.card: Any = None
        self.current_skill: str | None = None
        # Where Save writes, relative to skills/
        self.file_path: str | None = None
        self.exists = False
        self._tool_names: list[str] = []
        self._tools_hint: ui.label | None = None
        self._notes: ui.label | None = None

    async def render(self, skill_id: str, content: str | None = None) -> None:
        """Opens the skill `skill_id`; `content` (from the chat) replaces its
        text without saving it."""
        self.current_skill = skill_id
        self.container.clear()
        skill_file, err = await self.api_client.skills.get_file(skill_id)
        tool_infos, _ = await self.api_client.tools.fetch_infos()
        builtin = bool(skill_file and skill_file.builtin)
        self.exists = bool(skill_file) and not builtin
        if self.exists:
            self.file_path = skill_file.file_path
        else:
            self.file_path = f"{definition_slug(skill_id)}/SKILL.md"
        text = content if content is not None else (skill_file.content if skill_file else new_skill_text(skill_id))

        with self.container:
            self._render_header()
            if err:
                ui.label(f"Cannot open the skill '{skill_id}': {err}").classes("text-xs text-rose-600")
                return
            notes = []
            if content is not None:
                notes.append("Taken over (from a chat or a build), not saved yet.")
            if builtin:
                notes.append("Built into VAF: saving creates a project copy that replaces it.")
            elif not self.exists:
                notes.append(f"New skill: saving creates skills/{self.file_path}.")
            self._notes = None
            if notes:
                self._notes = ui.label(" ".join(notes)).classes(
                    "w-full text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-md p-2 mb-2"
                )
            picker = ToolPicker(tool_infos or [])
            fields = [
                {"key": "name", "label": "Skill name", "type": "text"},
                {"key": "version", "label": "Version", "type": "text"},
                {"key": "description", "label": "Description (when to load it)", "type": "text"},
                {"key": "tags", "label": "Tags", "type": "select", "multiple": True, "options": [],
                 "new_value_mode": "add-unique"},
                {"key": "tools", "label": "Tools it uses", "type": "select", "multiple": True,
                 "options": [ALL] + picker.names, "picker": picker.open, "picker_icon": "handyman",
                 "picker_tooltip": "Choose tools with explanations"},
            ]
            # Above the form: below the editor it would push the page into scrolling
            self._tools_hint = ui.label("").classes("text-xs text-amber-700 empty:hidden")
            self._tool_names = picker.names
            self.card = self.card_cls(fields=fields, initial_content=text, on_change=self._check_tools)
            self.card.set_field_options("tags", self._frontmatter_list(text, "tags"))
            self._check_tools(text)

    def _check_tools(self, text: str) -> None:
        """Tools named in the skill that VAF does not have (small models
        invent some) are shown in the field and named here."""
        if not self.card or self._tools_hint is None:
            return
        unknown = unknown_tools(self._frontmatter_list(text, "tools"), self._tool_names)
        self.card.set_field_options("tools", [ALL] + self._tool_names + unknown)
        self._tools_hint.set_text(
            f"Not a VAF tool: {', '.join(unknown)} — choose existing tools with 🛠." if unknown else ""
        )

    def text_of(self, skill_id: str) -> str | None:
        """The text shown for `skill_id`, with unsaved edits; None if the
        inspector shows something else (also after another inspector replaced it)."""
        if self.card is None or getattr(self.card, "is_deleted", False) or self.current_skill != skill_id:
            return None
        return self.card.get_full_content()

    @staticmethod
    def _frontmatter_list(text: str, key: str) -> list[str]:
        found = _frontmatter(text.splitlines(), 0)
        values = found[0].get(key) if found else None
        return [str(v) for v in values] if isinstance(values, list) else []

    def _render_header(self) -> None:
        with ui.row().classes(
            "w-full items-center justify-between pb-2 mb-3 border-b border-slate-200 flex-none h-[42px]"
        ):
            with ui.row().classes("items-center gap-2"):
                ui.label("SKILL").classes("text-xs font-bold text-slate-400 tracking-wider")
                ui.label(f"skills/{self.file_path}").classes("text-[10px] font-mono text-slate-400")
            with ui.row().classes("items-center gap-1"):
                ui.button("Save", icon="save", on_click=self.save).props(
                    "dense flat color=primary"
                ).classes("text-xs font-semibold")
                if self.exists:
                    ui.button(icon="delete", on_click=self.delete).props(
                        "flat round dense size=sm color=red"
                    ).tooltip("Delete SKILL.md (other files of the skill folder stay)")
                ui.button(icon="close", on_click=lambda: self.container.set_visibility(False)).props(
                    "flat round dense color=grey-7"
                ).tooltip("Close panel")

    async def save(self) -> None:
        if not self.card or not self.file_path or self.card.blocks_save():
            return
        content = self.card.get_full_content()
        if not skill_name_of(content):
            ui.notify("The skill needs a name in its frontmatter.", type="warning")
            return
        _, err = await self.api_client.files.save_file_content("skills", self.file_path, content)
        if err:
            ui.notify(f"Error saving skills/{self.file_path}: {err}", type="negative")
            return
        ui.notify(f"Saved skills/{self.file_path}", type="positive")
        if self._notes is not None:
            self._notes.set_visibility(False)  # saved: no longer "not saved yet"
        created = not self.exists
        self.exists = True
        notify_changed("skills", skill_name_of(content), "created" if created else "saved")
        if created:
            # Header with the delete button and without the "new" note
            await self.render(skill_name_of(content))

    async def delete(self) -> None:
        if not self.file_path:
            return
        with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 max-w-[400px]"):
            ui.label(f"Delete skills/{self.file_path}?").classes("text-sm font-bold")
            ui.label(
                "Other files in the skill's folder stay. If the project is a git repository "
                "and the file was committed, git can restore it."
            ).classes("text-xs text-slate-500")
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Cancel", on_click=lambda: dialog.submit(False)).props("flat")
                ui.button("Delete", on_click=lambda: dialog.submit(True)).props("color=negative")
        confirmed = await dialog
        dialog.delete()
        if not confirmed:
            return
        _, err = await self.api_client.files.delete_file("skills", self.file_path)
        if err:
            ui.notify(f"Could not delete skills/{self.file_path}: {err}", color="negative")
            return
        ui.notify(f"Deleted skills/{self.file_path}", color="positive")
        notify_changed("skills", self.current_skill or "", "deleted")
        self.card = None
        self.container.clear()
        self.container.set_visibility(False)
