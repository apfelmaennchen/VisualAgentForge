"""
Visual Agent Forge - The builder agent
======================================
`vaf_builder` writes agents, tasks and skills (it preloads the three
authoring skills). The Agents, Tasks and Skills views talk to it in their
Edit mode (ModeBar); the Skills view starts in Edit. Its file is
copied from the project template when a project does not have it yet, so it
uses the default model until the user changes it (or picks their own
builder agent in the selectors).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from nicegui import ui

from visual_agent_forge.config import settings
from visual_agent_forge.frontend.components.definition_files import add_button, create_definition
from visual_agent_forge.frontend.components.event_bus import bus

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


class ModeBar:
    """The Run/Edit toggle of the Agents, Tasks and Skills views (like the
    one in Flows) and the agent selector that follows it: in Run it is the
    *Agent* that runs (tasks) or tries (skills), in Edit the *Builder* that
    writes the file (vaf_builder unless chosen otherwise). Both choices are
    remembered. `run_selectable=False` (Agents view): in Run the chat talks
    to the edited agent itself, so the selector is only shown in Edit."""

    def __init__(
        self,
        api_client: Any,
        *,
        state: dict[str, str] | None = None,
        default_mode: str = "run",
        run_default: str = "default_agent",
        run_selectable: bool = True,
        on_change: Callable[[], Awaitable[None]] | None = None,
        on_state: Callable[[dict[str, str]], None] | None = None,
    ):
        state = state or {}
        self.api_client = api_client
        self.mode = state.get("mode") if state.get("mode") in ("run", "edit") else default_mode
        self.run_agent = state.get("agent") or run_default
        self.builder = state.get("builder") or BUILDER
        self.run_default = run_default
        self.run_selectable = run_selectable
        self.on_change = on_change
        self.on_state = on_state
        self.agents: list[str] = []
        self.toggle: ui.toggle | None = None
        self.select: ui.select | None = None

    @property
    def editing(self) -> bool:
        return self.mode == "edit"

    @property
    def chat_agent(self) -> str | None:
        """Who answers in the chat; None: the view decides (Agents in Run)."""
        if self.editing:
            return self.builder
        return self.run_agent if self.run_selectable else None

    def state(self) -> dict[str, str]:
        return {"mode": self.mode, "agent": self.run_agent, "builder": self.builder}

    def render_toggle(self) -> None:
        self.toggle = ui.toggle(
            {"run": "Run", "edit": "Edit"}, value=self.mode, on_change=lambda e: self._set_mode(e.value)
        ).props("dense no-caps toggle-color=primary").classes("flex-none").tooltip(
            "Run: use it (run a task, try an agent or skill). Edit: a builder agent writes it with you."
        )

    def render_select(self) -> None:
        self.select = (
            ui.select([], label="Agent", on_change=lambda e: self._set_agent(e.value))
            .props("dense options-dense outlined bg-white")
            .classes("flex-1 min-w-[150px]")
        )
        with self.select.add_slot("append"):
            ui.button(icon="preview").props("flat round dense color=primary size=sm").tooltip(
                "Open the agent in the inspector"
            ).on("click.stop", lambda: bus.emit("open_inspector", {"mode": "agent_config", "agent_id": self._selected()}))
            add_button("New agent").on("click.stop", self._new_agent)

    async def load(self) -> None:
        if self.editing:
            await ensure_builder(self.api_client)
        agents, err = await self.api_client.agents.fetch_available()
        if err or not agents:
            return
        self.agents = list(agents)
        if self.run_agent not in self.agents:
            self.run_agent = self.run_default if self.run_default in self.agents else self.agents[0]
        if self.builder not in self.agents:
            self.builder = BUILDER if BUILDER in self.agents else self.run_agent
        self._sync()

    def _selected(self) -> str:
        return self.builder if self.editing else self.run_agent

    def _sync(self) -> None:
        if self.toggle and self.toggle.value != self.mode:
            self.toggle.set_value(self.mode)
        if not self.select:
            return
        self.select._props["label"] = "Builder" if self.editing else "Agent"
        self.select.set_options(self.agents, value=self._selected() if self._selected() in self.agents else None)
        self.select.set_visibility(self.editing or self.run_selectable)
        self.select.tooltip(
            "The agent that writes with you (vaf_builder, or a builder of your own)" if self.editing
            else "The agent that runs it"
        )

    async def _set_mode(self, mode: str | None) -> None:
        if mode not in ("run", "edit") or mode == self.mode:
            return
        self.mode = mode
        await self.load()  # creates vaf_builder the first time Edit is chosen
        self._changed()
        if self.on_change:
            await self.on_change()

    async def _set_agent(self, name: str | None) -> None:
        if not name or name == self._selected():
            return
        if self.editing:
            self.builder = name
        else:
            self.run_agent = name
        self._changed()
        if self.on_change:
            await self.on_change()

    def _changed(self) -> None:
        if self.on_state:
            self.on_state(self.state())

    async def _new_agent(self) -> None:
        slug = await create_definition(self.api_client, "agents", self.agents)
        if not slug:
            return
        await self.load()
        if self.select:
            self.select.set_value(slug)
        bus.emit("open_inspector", {"mode": "agent_config", "agent_id": slug})
