"""
Visual Agent Forge - Agents view
================================
Editing and trying agents: the agent chosen under *Agent* is edited in the
agent inspector; *Chat with* is who answers in the chat — the agent itself
(to try it; the default) or, with ✎, `vaf_builder`, which writes agent
files that the "→ Agent inspector" button takes over. Each agent has its own chat session
(`agent-<name>`).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from nicegui import ui

from visual_agent_forge.frontend.components.builder import BUILDER, builder_toggle, ensure_builder, show_toggle
from visual_agent_forge.frontend.components.chat_ui import ChatUI
from visual_agent_forge.frontend.components.definition_files import (
    DEFINITIONS_CHANGED,
    add_button,
    create_definition,
    definition_slug,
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
    ):
        """`state` is {"agent": name, "chat_with": name} from last time."""
        state = state or {}
        self.api_client = api_client
        self.agent_id = state.get("agent") or DEFAULT_AGENT
        self.chat_with = state.get("chat_with") or self.agent_id
        self.on_state_change = on_state_change
        self.agents: list[str] = []
        self.agent_select: ui.select | None = None
        self.chat_select: ui.select | None = None
        self.builder_button: ui.button | None = None
        self._before_builder: str | None = None
        self.chat = ChatUI(
            api_client=api_client, job_store=job_store, agent_id=self.chat_with,
            session_id=session_for(self.agent_id), header=self._header, fixed=True, task_button=False,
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
        await self._load_agents()
        if self.agent_id not in self.agents:
            self.agent_id = DEFAULT_AGENT if DEFAULT_AGENT in self.agents else next(iter(self.agents), DEFAULT_AGENT)
        if self.chat_with not in self.agents:
            self.chat_with = self.agent_id
        self._sync_selects()
        show_toggle(self.builder_button, self.chat_with == BUILDER, self.agent_id)
        self.chat.agent_id = self.chat_with
        self.chat.session_id = session_for(self.agent_id)
        await self.chat.initialize()
        self._open_inspector(keep_open=True)

    def _header(self) -> None:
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
        self.chat_select = (
            ui.select([self.chat_with], value=self.chat_with, label="Chat with",
                      on_change=lambda e: self._select_chat_with(e.value))
            .props("dense options-dense outlined bg-white")
            .classes("flex-1 min-w-[150px]")
            .tooltip("Who answers in the chat: the agent itself to try it, or vaf_builder (✎) to write it")
        )
        self.builder_button = builder_toggle(self._toggle_builder)

    # --- data --------------------------------------------------------------

    async def _load_agents(self) -> None:
        agents, err = await self.api_client.agents.fetch_available()
        if err:
            ui.notify(f"⚠️ Agents error: {err}", color="warning")
            return
        self.agents = list(agents or [])
        self._sync_selects()

    def _sync_selects(self) -> None:
        if self.agent_select:
            self.agent_select.set_options(self.agents, value=self.agent_id if self.agent_id in self.agents else None)
        if self.chat_select:
            self.chat_select.set_options(self.agents, value=self.chat_with if self.chat_with in self.agents else None)

    def _remember(self) -> None:
        if self.on_state_change:
            self.on_state_change({"agent": self.agent_id, "chat_with": self.chat_with})

    # --- actions -----------------------------------------------------------

    async def _select_agent(self, agent_id: str | None) -> None:
        if not agent_id or agent_id == self.agent_id:
            return
        previous = self.agent_id
        self.agent_id = agent_id
        if self.agent_select and self.agent_select.value != agent_id:
            self.agent_select.set_value(agent_id)
        # Trying the agent is the default; a chosen helper stays chosen
        if self.chat_with == previous:
            self._select_chat_with(agent_id)
        self._remember()
        await self.chat._on_session_changed(session_for(agent_id))
        self._open_inspector(keep_open=True)

    def _select_chat_with(self, agent_id: str | None) -> None:
        if not agent_id:
            return
        self.chat_with = agent_id
        self.chat.agent_id = agent_id
        if self.chat_select and self.chat_select.value != agent_id:
            self.chat_select.set_value(agent_id)
        show_toggle(self.builder_button, agent_id == BUILDER, self._before_builder or self.agent_id)
        self._remember()

    async def _toggle_builder(self) -> None:
        """✎: chat with vaf_builder to write the agent; again: back."""
        if self.chat_with != BUILDER:
            await ensure_builder(self.api_client)
            await self._load_agents()
            self._before_builder = self.chat_with
            self._select_chat_with(BUILDER)
        else:
            self._select_chat_with(self._before_builder if self._before_builder in self.agents else self.agent_id)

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
            if data.get("action") == "created" and name in self.agents and name != self.agent_id:
                # e.g. an agent taken over from the chat and saved: try it now
                await self._select_agent(name)
