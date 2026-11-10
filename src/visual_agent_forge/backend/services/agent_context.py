"""
Visual Agent Forge - What an Agent Costs Before the First Question
==================================================================
Every call of an agent carries its system prompt, its skills' summaries
and its tools' descriptions; with many tools that is thousands of tokens
before the user's first word, prefilled again in every new chat. Ollama
counts them for the agent's model: three calls with one output token,

1. the system prompt without skills,
2. with the skills' summaries,
3. with the tools as well,

and the differences are the parts. The count comes from the model, not
from text length: each chat template renders tools its own way (for
gemma4 the text-length estimate came out about 20 % high). Each call starts with a
fresh marker so Ollama cannot reuse a cached prompt of an earlier call.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

import ollama

from visual_agent_forge.backend.core.frontmatter import split_frontmatter
from visual_agent_forge.backend.forge.ollama_agent.agent_factory import AgentFactory
from visual_agent_forge.backend.forge.tools import resolve_tools
from visual_agent_forge.backend.forge.tools.tool_executor import OUTSIDE_CONTENT_RULE, ToolExecutor
from visual_agent_forge.backend.schemas.agent_files import AgentConfig
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.config import settings
from visual_agent_forge.schemas.agents import (
    AgentContextCost,
    ContextPart,
    PromptAddition,
    SystemPromptPreview,
)

QUESTION = "."


def parse(content: str) -> AgentConfig:
    """The agent file's text (saved or not); ValueError if it is not one."""
    frontmatter, body = split_frontmatter(content, "the agent file")
    frontmatter.setdefault("name", "agent")
    return AgentConfig(**frontmatter, system_prompt=body.strip())


def prompt_parts(project: ProjectContext, agent: AgentConfig) -> tuple[str, str, list[dict[str, Any]]]:
    """(system prompt without skills, with skills, tool schemas) as the agent's calls carry them."""
    tools = resolve_tools(agent.tools) or []
    executor = ToolExecutor(tools=tools) if tools else None
    factory = AgentFactory(project_dir=Path(project.path))
    return (factory.system_prompt(agent, executor, with_skills=False),
            factory.system_prompt(agent, executor),
            [tool.ollama_schema for tool in tools])


def system_prompt_preview(project: ProjectContext, agent: AgentConfig, task: bool = False) -> SystemPromptPreview:
    """The system prompt a chat (or, with `task`, a task or flow step) sends
    this agent, built by AgentFactory as a run builds it, and each part VAF
    adds to the agent file's text, with the reason. Nothing is hidden: what
    is not in the file is listed here."""
    tools = resolve_tools(agent.tools) or []
    executor = ToolExecutor(tools=tools) if tools else None
    prompt = AgentFactory(project_dir=Path(project.path)).system_prompt(agent, executor, task=task)
    own = agent.system_prompt or ""
    additions = []
    if not own.strip():
        additions.append(PromptAddition(title="Default system prompt",
                                        reason="The agent file has no text after its frontmatter."))
    skills = ", ".join(agent.skills or [])
    if "## Your skills" in prompt and "## Your skills" not in own:
        additions.append(PromptAddition(title="Your skills",
                                        reason=f"preload_skills: true: the instructions of its skills ({skills})."))
    elif "## Available skills" in prompt and "## Available skills" not in own:
        additions.append(PromptAddition(title="Available skills",
                                        reason=f"skills: {skills}: their names and descriptions, to load when needed."))
    elif any(f"{key}" in own for key in ("formatted_skills", "skills_list")):
        additions.append(PromptAddition(title="Skill list in the text",
                                        reason="Its placeholder {{ formatted_skills }} is filled with the skills."))
    if OUTSIDE_CONTENT_RULE in prompt:
        readers = [getattr(tool, "tool_name", "") for tool in tools if getattr(tool, "external_content", False)]
        why = []
        if readers:
            why.append(f"its tools {', '.join(readers)} bring outside content")
        if task:
            why.append("a task's inputs come framed as data")
        additions.append(PromptAddition(title="Outside content",
                                        reason="Added because " + " and ".join(why) + "."))
    return SystemPromptPreview(prompt=prompt, additions=additions,
                               tools=[getattr(tool, "tool_name", "") for tool in tools])


def _count(client: Any, model: str, system: str, tools: list[dict[str, Any]] | None, options: dict[str, Any]) -> int:
    # A new marker first: no prefix of an earlier call to reuse from the cache
    marker = f"[{uuid.uuid4().hex[:8]}]\n"
    answer = client.chat(model=model, messages=[{"role": "system", "content": marker + system},
                                                {"role": "user", "content": QUESTION}],
                         tools=tools or None, stream=False, think=False,
                         options={**options, "num_predict": 1})
    data = answer if isinstance(answer, dict) else answer.model_dump()
    return int(data.get("prompt_eval_count") or 0)


def measure(project: ProjectContext, agent: AgentConfig, client: Any = None) -> AgentContextCost:
    """Raises ollama.ResponseError / ConnectionError when the model cannot answer."""
    client = client or ollama.Client(host=settings.OLLAMA_URL)
    without_skills, system, schemas = prompt_parts(project, agent)
    options = {key: value for key, value in agent.options.model_dump(exclude_none=True).items()
               if key in ("num_ctx", "num_gpu", "draft_num_predict")}
    prompt = _count(client, agent.model, without_skills, None, options)
    with_skills = _count(client, agent.model, system, None, options) if system != without_skills else prompt
    total = _count(client, agent.model, system, schemas, options) if schemas else with_skills
    tools = max(0, total - with_skills)
    cost = AgentContextCost(model=agent.model, num_ctx=agent.options.num_ctx, total=total, prompt=prompt,
                            skills=max(0, with_skills - prompt), tools=tools, tool_count=len(schemas),
                            per_tool=_shares(schemas, tools))
    estimate = sum(len(json.dumps(s)) for s in schemas) // 8
    if schemas and tools < estimate:
        cost.note = ("The tools count less than their text suggests: Ollama may have reused a cached prompt. "
                     "Measure again.")
    if agent.options.num_ctx and total >= agent.options.num_ctx:
        cost.note = (f"It does not fit: {total:,} tokens or more in a context of {agent.options.num_ctx:,}; "
                     "Ollama cut the prompt. Raise num_ctx or give the agent fewer tools.")
    return cost


def _shares(schemas: list[dict[str, Any]], tools: int) -> list[ContextPart]:
    """Each tool's part of the measured total, by the length of its description."""
    sizes = {schema["function"]["name"]: len(json.dumps(schema)) for schema in schemas}
    whole = sum(sizes.values()) or 1
    parts = [ContextPart(name=name, tokens=round(tools * size / whole)) for name, size in sizes.items()]
    return sorted(parts, key=lambda part: -part.tokens)



