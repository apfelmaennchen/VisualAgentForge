"""
Visual Agent Forge - Agent contracts
====================================
What GET /api/v1/agents and /api/v1/agents/{id} tell API clients. The
agent file itself is parsed into backend.schemas.agent_files.AgentConfig
(defaults and the model alias come from the app settings); this is its
result as data.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class AgentNameResponse(BaseModel):
    agents: list[str]
    count: int = 0
    builtin: list[str] = Field(default_factory=list, description="Ids that ship with VAF (a project file may replace them)")


class AgentFile(BaseModel):
    """An agent's file for the inspector: the project's own, or the
    built-in one (saving that creates a project copy, which replaces it)."""

    agent_id: str
    content: str
    builtin: bool = Field(default=False, description="Ships with VAF")
    overridden: bool = Field(default=False, description="Built in, replaced by the project's own file")


class AgentInfo(BaseModel):
    """One agent as its file describes it, the model alias resolved."""

    name: str
    model: str
    max_tool_turns: int
    tools: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    approval_required: list[str] = Field(default_factory=list)
    auto_approve: list[str] = Field(default_factory=list)
    options: dict[str, Any] = Field(default_factory=dict)
    system_prompt: str = ""
    include_thinking_history: bool | Literal["auto"] = "auto"
    preload_skills: bool = False
    session: str | None = Field(default=None, description="The agent's own conversation, if it has one")


# --- what an agent costs before the first question (POST /agents/context) ----------

# Tokens are estimated from text length until measured: about 4 characters
# each in English prose; each chat template renders tools its own way, so
# the agent inspector also lets the model count (gemma4: about 20 % less)
CHARS_PER_TOKEN = 4


def estimate_tokens(text: str) -> int:
    return (len(text) + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN


class AgentContextRequest(BaseModel):
    content: str = Field(..., description="The agent file as the inspector has it (saved or not)")


class SystemPromptRequest(BaseModel):
    content: str = Field(..., description="The agent file as the inspector has it (saved or not)")
    task: bool = Field(default=False, description="As a task or flow step runs it (else: as in the chat)")


class PromptAddition(BaseModel):
    title: str = Field(..., description="What VAF adds, e.g. 'Outside content'")
    reason: str = Field(..., description="Why, from the agent file or the run")


class SystemPromptPreview(BaseModel):
    """The system prompt as VAF sends it, built by the same code as a run,
    and what in it does not come from the agent file."""

    prompt: str
    additions: list[PromptAddition] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list,
                             description="Tools whose descriptions go along with every call (not in the text)")


class ContextPart(BaseModel):
    name: str
    tokens: int


class AgentContextCost(BaseModel):
    """Tokens an agent fills before the user's first word: its system
    prompt, its skills' summaries and its tools' descriptions, counted by
    Ollama with the agent's model and num_ctx."""

    model: str
    num_ctx: int | None = Field(default=None, description="The agent's; None: Ollama's default")
    total: int = Field(..., description="Everything, with a one-character question")
    prompt: int = Field(..., description="The system prompt without the skills")
    skills: int = 0
    tools: int = 0
    tool_count: int = 0
    per_tool: list[ContextPart] = Field(
        default_factory=list,
        description="Each tool's share of `tools`, split by the length of its description, largest first")
    note: str | None = Field(default=None, description="A doubt about the numbers, e.g. a cached prompt")
