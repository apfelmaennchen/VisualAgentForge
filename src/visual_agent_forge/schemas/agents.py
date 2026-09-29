"""
Visual Agent Forge - Agent contracts
====================================
What GET /api/v1/agents and /api/v1/agents/{id} tell API clients. The
agent file itself is parsed into backend.schemas.agent_files.AgentConfig
(defaults and the model alias come from the app settings); this is its
result as data.
"""

from __future__ import annotations

from typing import Any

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
    include_thinking_history: bool = False
    preload_skills: bool = False
    session: str | None = Field(default=None, description="The agent's own conversation, if it has one")
