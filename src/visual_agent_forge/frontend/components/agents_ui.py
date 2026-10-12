"""
Visual Agent Forge - Agents view
================================
Editing and trying agents: the agent chosen under *Agent* is edited in the
agent inspector. Run: the chat talks to that agent, to try it. Edit: it
talks to a builder agent (vaf_builder unless chosen otherwise) that writes
agent files the "→ Agent inspector" button takes over. Each agent has one
chat session for both (`agent-<name>`).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from nicegui import ui

from visual_agent_forge.frontend.components.builder import ModeBar
from visual_agent_forge.frontend.components.chat_ui import ChatUI
from visual_agent_forge.frontend.components.definition_files import (
    DEFINITIONS_CHANGED,
    IncludeBox,
    add_button,
    create_definition,
    definition_slug,
    definition_text,
    grouped_options,
    is_own_event,
)
from visual_agent_forge.frontend.components.event_bus import bus

DEFAULT_AGENT = "default_agent"


def session_for(agent_id: str | None) -> str:
    return f"agent-{definition_slug(agent_id or DEFAULT_AGENT)}"


class AgentsUI:
    def __init__(
        self,
        api_client: Any,
        job_store: Any,
        state: dict[str, str] | None = None,
        on_state_change: Callable[[dict[str, str]], None] | None = None,
        bar_state: dict[str, str] | None = None,
        on_bar_state: Callable[[dict[str, str]], None] | None = None,
        agent_text: Callable[[str], str | None] | None = None,
    ):
        """`state` is {"agent": name} and `bar_state` the Run/Edit mode with
        its builder, both remembered from last time. `agent_text(name)` is the
        agent file in the inspector (with unsaved edits), None if it shows
        something else."""
        state = state or {}
        self.api_client = api_client
        self.agent_id = state.get("agent") or DEFAULT_AGENT
        self.on_state_change = on_state_change
        self.agents: list[str] = []
        self._paths: dict[str, str] = {}  # agent id -> file below agents/ (for the folder)
        self.agent_select: ui.select | None = None
        self.bar = ModeBar(api_client, state=bar_state, default_mode="run", run_selectable=False,
                           on_change=self._mode_changed, on_state=on_bar_state)
        self.agent_text = agent_text
        # Edit: the builder reviews or improves the file
        self.include = IncludeBox("Include agent file", "agent file", self._definition_file)
        self.chat = ChatUI(
            api_client=api_client, job_store=job_store, agent_id=self._chat_agent(),
            session_id=session_for(self.agent_id), header=self._header, fixed=True, task_button=False,
            input_addon=lambda: self.include.render(self.bar.editing), prepare_prompt=self.include.prepare, fresh_runs=True,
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
        await self.bar.load()
        await self._load_agents()
        if self.agent_id not in self.agents:
            self.agent_id = DEFAULT_AGENT if DEFAULT_AGENT in self.agents else next(iter(self.agents), DEFAULT_AGENT)
        self._sync_select()
        self.chat.agent_id = self._chat_agent()
        self.chat.session_id = session_for(self.agent_id)
        await self.chat.initialize()
        self._open_inspector(keep_open=True)

    def _chat_agent(self) -> str:
        """Run: the agent itself; Edit: the builder."""
        return self.bar.chat_agent or self.agent_id

    def _header(self) -> None:
        self.bar.render_toggle()
        self.agent_select = (
            ui.select([self.agent_id], value=self.agent_id, label="Agent",
                      on_change=lambda e: self._select_agent(e.value))
            .props("dense options-dense outlined bg-white")
            .classes("flex-[1.5] min-w-[180px]")
        )
        with self.agent_select.add_slot("append"):
            ui.button(icon="preview").props("flat round dense color=primary size=sm").tooltip(
                "Open the agent in the inspector"
            ).on("click.stop", lambda: self._open_inspector())
            add_button("New agent").on("click.stop", self._new_agent)
        # In Edit: the builder; in Run the chat talks to the agent itself
        self.bar.render_select()

    # --- data --------------------------------------------------------------

    async def _load_agents(self) -> None:
        agents, err = await self.api_client.agents.fetch_available()
        if err:
            ui.notify(f"⚠️ Agents error: {err}", color="warning")
            return
        self.agents = list(agents or [])
        self._paths, _ = await self.api_client.files.definition_paths("agents")
        self._sync_select()

    def _sync_select(self) -> None:
        if self.agent_select:
            options = grouped_options({a: a for a in self.agents}, self._paths or {})
            self.agent_select.set_options(options, value=self.agent_id if self.agent_id in self.agents else None)

    def _remember(self) -> None:
        if self.on_state_change:
            self.on_state_change({"agent": self.agent_id})

    # --- actions -----------------------------------------------------------

    async def _mode_changed(self) -> None:
        self.chat.agent_id = self._chat_agent()
        self.include.set_visible(self.bar.editing)

    async def _select_agent(self, agent_id: str | None) -> None:
        if not agent_id or agent_id == self.agent_id:
            return
        self.agent_id = agent_id
        if self.agent_select and self.agent_select.value != agent_id:
            self.agent_select.set_value(agent_id)
        self.chat.agent_id = self._chat_agent()
        self._remember()
        await self.chat.switch_session(session_for(agent_id))
        self._open_inspector(keep_open=True)

    async def _definition_file(self) -> tuple[str, str] | None:
        name = self.agent_id
        text = await definition_text(self.api_client, "agents", name, self.agent_text) if name else None
        return (f"The current agents/{name}.md", text) if text else None

    def _open_inspector(self, keep_open: bool = False) -> None:
        """The ◉ button toggles the inspector; choosing an agent only opens it."""
        bus.emit("open_inspector", {"mode": "agent_config", "agent_id": self.agent_id, "keep_open": keep_open})

    async def _new_agent(self) -> None:
        slug = await create_definition(self.api_client, "agents", self.agents)
        if slug:
            await self._load_agents()
            await self._select_agent(slug)

    async def _on_definitions_changed(self, data: Any) -> None:
        if not is_own_event(data, self._client) or data.get("kind") != "agents":
            return
        with self._client:
            name = data.get("name")
            if data.get("action") == "deleted" and name == self.agent_id:
                self.agent_id = DEFAULT_AGENT
            await self._load_agents()
            await self.bar.load()
            if data.get("action") == "created" and name in self.agents and name != self.agent_id:
                # e.g. an agent taken over from the chat and saved: try it now
                await self._select_agent(name)
