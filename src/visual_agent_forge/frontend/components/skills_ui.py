"""
Visual Agent Forge - Skills view
================================
Writing skills with an assistant: the Workbench chat, tidied up for this one
job. The agent is `skill_builder` (created in the project from the template
if it is missing), each skill has its own session (`skill-<name>`), so
improving it days later continues the conversation. The skill itself is
edited in the skill inspector; answers with a SKILL.md have a button that
takes it over there. Nothing is written until the user saves.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from nicegui import ui

from visual_agent_forge.config import settings
from visual_agent_forge.frontend.components.chat_ui import ChatUI
from visual_agent_forge.frontend.components.definition_files import (
    DEFINITIONS_CHANGED,
    add_button,
    create_definition,
    definition_slug,
    is_own_event,
)
from visual_agent_forge.frontend.components.event_bus import bus
from visual_agent_forge.frontend.components.skill_inspector import with_skill

AGENT = "skill_builder"


def session_for(skill: str | None) -> str:
    return f"skill-{definition_slug(skill)}" if skill else "skill-new"


class SkillsUI:
    def __init__(
        self,
        api_client: Any,
        job_store: Any,
        skill: str | None = None,
        on_skill_change: Callable[[str], None] | None = None,
        skill_text: Callable[[str], str | None] | None = None,
        agent: str | None = None,
        on_agent_change: Callable[[str], None] | None = None,
    ):
        """`skill_text(name)` is the skill's text in the inspector (with
        unsaved edits), None if the inspector shows another one. `agent`
        answers in the chat: skill_builder unless chosen otherwise."""
        self.api_client = api_client
        self.skill = skill
        self.agent_id = agent or AGENT
        self.on_agent_change = on_agent_change
        self.agent_select: ui.select | None = None
        self.on_skill_change = on_skill_change
        self.skill_text = skill_text
        self.skill_select: ui.select | None = None
        self.include_box: ui.checkbox | None = None
        self._pending: list[str] = []  # new skills not saved yet
        self.chat = ChatUI(
            api_client=api_client, job_store=job_store, agent_id=self.agent_id,
            session_id=session_for(skill), header=self._header, fixed=True,
            input_addon=self._input_addon, prepare_prompt=self._with_skill,
            task_button=False,
        )
        self._client: Any = None

    def render(self) -> None:
        self._client = ui.context.client
        bus.on(DEFINITIONS_CHANGED, self._on_definitions_changed)
        self.chat.render()

    def dispose(self) -> None:
        bus.off(DEFINITIONS_CHANGED, self._on_definitions_changed)
        self.chat.dispose()

    async def initialize(self) -> None:
        await self._ensure_agent()
        await self._load_agents()
        names = await self._load_skills()
        if self.skill not in names:
            self.skill = next(iter(names), None)
        if self.skill_select:
            self.skill_select.set_value(self.skill)
        self.chat.session_id = session_for(self.skill)
        await self.chat.initialize()
        self._open_inspector(keep_open=True)

    def _header(self) -> None:
        self.skill_select = (
            ui.select([], label="Skill", on_change=lambda e: self._select(e.value))
            .props("dense options-dense outlined bg-white")
            .classes("flex-[1.5] min-w-[220px]")
        )
        with self.skill_select.add_slot("append"):
            ui.button(icon="preview").props("flat round dense color=primary size=sm").tooltip(
                "Open the skill in the inspector"
            ).on("click.stop", lambda: self._open_inspector())
            add_button("New skill").on("click.stop", self._new_skill)
        # Like the Tasks view: who answers in the chat (skill_builder unless chosen otherwise)
        self.agent_select = (
            ui.select([self.agent_id], value=self.agent_id, label="Agent",
                      on_change=lambda e: self._select_agent(e.value))
            .props("dense options-dense outlined bg-white")
            .classes("flex-1 min-w-[150px]")
        )
        with self.agent_select.add_slot("append"):
            ui.button(icon="preview").props("flat round dense color=primary size=sm").tooltip(
                "Open the agent in the inspector"
            ).on("click.stop", lambda: bus.emit("open_inspector", {"mode": "agent_config", "agent_id": self.agent_id}))
            add_button("New agent").on("click.stop", self._new_agent)

    async def _load_agents(self) -> None:
        agents, err = await self.api_client.agents.fetch_available()
        if err or not agents:
            return
        if self.agent_id not in agents:
            self.agent_id = AGENT if AGENT in agents else agents[0]
        self.chat.agent_id = self.agent_id
        if self.agent_select:
            self.agent_select.set_options(list(agents), value=self.agent_id)

    def _select_agent(self, agent_id: str | None) -> None:
        if not agent_id:
            return
        self.agent_id = agent_id
        self.chat.agent_id = agent_id
        if self.on_agent_change:
            self.on_agent_change(agent_id)

    async def _new_agent(self) -> None:
        options = list(self.agent_select.options) if self.agent_select else []
        slug = await create_definition(self.api_client, "agents", options)
        if not slug:
            return
        await self._load_agents()
        if self.agent_select:
            self.agent_select.set_value(slug)
        bus.emit("open_inspector", {"mode": "agent_config", "agent_id": slug})

    def _input_addon(self) -> None:
        self.include_box = ui.checkbox("Include SKILL.md").props("dense").classes(
            "text-xs text-slate-600 flex-none"
        ).tooltip("Send the skill as it is in the inspector (also unsaved edits) with this "
                  "message, e.g. for a review. Unticks itself after sending.")

    async def _with_skill(self, prompt: str) -> str:
        if not (self.include_box and self.include_box.value and self.skill):
            return prompt
        self.include_box.set_value(False)  # once: the history keeps it
        text = self.skill_text(self.skill) if self.skill_text else None
        if text is None:
            skill_file, _ = await self.api_client.skills.get_file(self.skill)
            text = skill_file.content if skill_file else None
        if not text:
            ui.notify(f"'{self.skill}' has no SKILL.md yet.", color="warning")
            return prompt
        return with_skill(prompt, self.skill, text)

    async def _ensure_agent(self) -> None:
        """The assistant's agent file, from the project template if missing."""
        agents, err = await self.api_client.agents.fetch_available()
        if err or AGENT in (agents or []):
            return
        template = settings.TEMPLATES_DIR / "agents" / f"{AGENT}.md"
        _, save_err = await self.api_client.files.save_file_content(
            "agents", f"{AGENT}.md", template.read_text(encoding="utf-8")
        )
        if save_err:
            ui.notify(f"Could not create agents/{AGENT}.md: {save_err}", color="negative")
        else:
            ui.notify(f"Created agents/{AGENT}.md (the skill assistant; change its model there).",
                      color="info")

    async def _load_skills(self) -> list[str]:
        skills, err = await self.api_client.skills.fetch_infos()
        if err:
            ui.notify(f"⚠️ Skills error: {err}", color="warning")
        # Project skills first, then the built-in ones (opened to copy them)
        ordered = sorted(skills or [], key=lambda s: (s.builtin, s.name.lower()))
        options = {s.name: f"{s.name} (built-in)" if s.builtin else s.name for s in ordered}
        self._pending = [p for p in self._pending if p not in options]
        options = {**{p: f"{p} (new)" for p in self._pending}, **options}
        if self.skill_select:
            self.skill_select.set_options(options, value=self.skill if self.skill in options else None)
        return list(options)

    async def _select(self, skill: str | None) -> None:
        if not skill or skill == self.skill:
            return
        self.skill = skill
        if self.on_skill_change:
            self.on_skill_change(skill)
        await self.chat._on_session_changed(session_for(skill))
        self._open_inspector(keep_open=True)

    def _open_inspector(self, keep_open: bool = False) -> None:
        """The ◉ button toggles the inspector; choosing a skill only opens it."""
        if self.skill:
            bus.emit("open_inspector", {"mode": "skill_config", "skill_id": self.skill, "keep_open": keep_open})

    async def _new_skill(self) -> None:
        with ui.dialog() as dialog, ui.card().classes("p-4 gap-3 min-w-[320px]"):
            ui.label("New skill").classes("text-sm font-bold")
            name = ui.input("Name", placeholder="e.g. Weekly client report").props("dense outlined autofocus")
            file_label = ui.label("").classes("text-[10px] font-mono text-slate-500")
            name.on_value_change(lambda e: file_label.set_text(
                f"skills/{definition_slug(e.value)}/SKILL.md" if definition_slug(e.value) else ""
            ))
            name.on("keydown.enter", lambda: dialog.submit(name.value))
            ui.label("Describe the skill in the chat; the file is written when you save it "
                     "in the inspector.").classes("text-xs text-slate-500")
            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Cancel", on_click=lambda: dialog.submit(None)).props("flat")
                ui.button("Create", on_click=lambda: dialog.submit(name.value)).props("color=primary")
        value = await dialog
        dialog.delete()
        slug = definition_slug(value or "")
        if not slug:
            return
        if slug not in self._pending:
            self._pending.append(slug)
        await self._load_skills()
        if self.skill_select:
            self.skill_select.set_value(slug)

    async def _on_definitions_changed(self, data: Any) -> None:
        if not is_own_event(data, self._client) or data.get("kind") not in ("skills", "agents"):
            return
        with self._client:
            if data.get("kind") == "agents":
                await self._load_agents()
                return
            if data.get("action") == "deleted" and data.get("name") == self.skill:
                self.skill = None
            if data.get("action") == "created" and data.get("name"):
                self.skill = data["name"]
            await self._load_skills()
