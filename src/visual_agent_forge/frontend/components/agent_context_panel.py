"""
Visual Agent Forge - Context cost in the agent inspector
========================================================
What an agent fills before the user's first word: its system prompt, its
skills' summaries and its tools' descriptions, in every call and in every
new chat prefilled again. While the file is edited the panel estimates it
from text length; *Measure* lets the agent's model count it (POST
/api/v1/agents/context): each chat template renders tools its own way,
so only the count is exact.
"""

from __future__ import annotations

from typing import Any

from nicegui import ui

from visual_agent_forge.config import settings
from visual_agent_forge.frontend.components.frontmatter_document import FrontmatterDocument, FrontmatterError
from visual_agent_forge.schemas.agents import AgentContextCost, estimate_tokens
from visual_agent_forge.schemas.skills import SkillSummary
from visual_agent_forge.schemas.tools import ToolInfo

TOP_TOOLS = 5


def estimate(agent_text: str, tools: list[ToolInfo], skills: list[SkillSummary]) -> dict[str, Any] | None:
    """{prompt, skills, tools, tool_count, num_ctx} from text length; None
    if the text is no agent file."""
    try:
        doc = FrontmatterDocument(agent_text)
    except FrontmatterError:
        return None
    names = [str(n) for n in doc.get(["tools"]) or []]
    chosen = tools if "*" in names else [t for t in tools if t.name in names]
    skill_names = [str(n) for n in doc.get(["skills"]) or []]
    chosen_skills = skills if "*" in skill_names else [s for s in skills if s.name in skill_names]
    num_ctx = (doc.get(["options"]) or {}).get("num_ctx") if isinstance(doc.get(["options"]), dict) else None
    if num_ctx == "default":
        num_ctx = settings.DEFAULT_CONTEXT
    # preload_skills puts the whole instructions in, not the summaries
    # (vaf_builder: 353 estimated, 8,051 measured); never with skills: ['*']
    preload = doc.get(["preload_skills"]) is True and "*" not in skill_names
    return {
        "prompt": estimate_tokens(doc.body),
        "skills": sum((s.instructions_tokens or estimate_tokens(s.description)) if preload
                      else estimate_tokens(f"- {s.name}: {s.description}") for s in chosen_skills),
        "tools": sum(t.prompt_tokens for t in chosen),
        "tool_count": len(chosen),
        "num_ctx": num_ctx if isinstance(num_ctx, int) else None,
    }


def of_context(tokens: int, num_ctx: int | None) -> str:
    if not num_ctx:
        return f"{tokens:,} tokens (no num_ctx: Ollama's default context)"
    return f"{tokens:,} tokens of {num_ctx:,} ({tokens / num_ctx:.0%})"


class ContextCostPanel:
    """The panel under the agent form: the estimate, kept current while the
    file is edited, and the measured count after *Measure*."""

    def __init__(self, api_client: Any, tools: list[ToolInfo], skills: list[SkillSummary], text_of: Any):
        self.api_client = api_client
        self.tools = tools
        self.skills = skills
        self.text_of = text_of  # the agent file as the form has it now
        self.estimate_label: ui.label | None = None
        self.result: ui.column | None = None
        self.button: ui.button | None = None
        self.chip: ui.button | None = None

    def render_badge(self, agent_text: str) -> None:
        """A chip in the inspector's header ('≈ 2,400 tok · 7 %'); a click
        opens the details and *Measure*."""
        from visual_agent_forge.frontend.components.definition_files import CHIP_CLASSES, CHIP_PROPS

        with ui.button("").props(CHIP_PROPS).classes(CHIP_CLASSES).tooltip(
                "What the agent costs before the first question; click for details and Measure") as chip:
            self.chip = chip
            with ui.menu(), ui.column().classes("w-[360px] p-1 gap-0"):
                self.render(agent_text)

    def render(self, agent_text: str) -> None:
        with ui.column().classes("w-full gap-1 p-2 rounded-md bg-slate-50 border border-slate-200"):
            with ui.row().classes("w-full items-center gap-2 no-wrap"):
                ui.icon("data_usage", color="grey-7").classes("text-base")
                ui.label("Before the first question").classes("text-xs font-semibold text-slate-700")
                ui.space()
                self.button = ui.button("Measure", icon="straighten", on_click=self.measure).props(
                    "flat dense no-caps size=sm color=primary").tooltip(
                    "Let the agent's model count it (three short calls, a few seconds; loads the model)")
            self.estimate_label = ui.label("").classes("text-xs text-slate-600")
            self.result = ui.column().classes("w-full gap-0")
        self.update(agent_text)

    def update(self, agent_text: str) -> None:
        if self.estimate_label is None:
            return
        parts = estimate(agent_text, self.tools, self.skills)
        if parts is None:
            self.estimate_label.set_text("")
            return
        total = parts["prompt"] + parts["skills"] + parts["tools"]
        if self.chip is not None:
            share = f" · {total / parts['num_ctx']:.0%}" if parts["num_ctx"] else ""
            self.chip.set_text(f"≈ {total:,} tok{share}")
        self.estimate_label.set_text(
            f"Estimate: ≈ {of_context(total, parts['num_ctx'])} · prompt ≈ {parts['prompt']:,} · "
            f"skills ≈ {parts['skills']:,} · tools ≈ {parts['tools']:,} ({parts['tool_count']}). "
            "From text length; models render tools differently, Measure counts.")

    async def measure(self) -> None:
        if self.button is None or self.result is None:
            return
        self.button.props("loading")
        try:
            cost, err = await self.api_client.agents.measure_context(self.text_of())
        finally:
            if self.button.client.has_socket_connection:
                self.button.props(remove="loading")
        self.result.clear()
        with self.result:
            if err or cost is None:
                ui.label(f"✘ {err}").classes("text-xs text-red-700")
                return
            self._show(cost)

    def _show(self, cost: AgentContextCost) -> None:
        if self.chip is not None:
            # Measured: the chip says the count (no ≈) until the next edit
            share = f" · {cost.total / cost.num_ctx:.0%}" if cost.num_ctx else ""
            self.chip.set_text(f"{cost.total:,} tok{share}")
        ui.label(f"Measured with {cost.model}: {of_context(cost.total, cost.num_ctx)}").classes(
            "text-xs font-semibold text-slate-800")
        ui.label(f"prompt {cost.prompt:,} · skills {cost.skills:,} · tools {cost.tools:,} ({cost.tool_count})").classes(
            "text-xs text-slate-700")
        if cost.per_tool:
            largest = ", ".join(f"{p.name} {p.tokens:,}" for p in cost.per_tool[:TOP_TOOLS])
            ui.label(f"Largest tools: {largest}").classes("text-[11px] text-slate-500").tooltip(
                "Each tool's share of the measured tools, split by the length of its description")
        if cost.note:
            ui.label(cost.note).classes("text-xs text-amber-800")
