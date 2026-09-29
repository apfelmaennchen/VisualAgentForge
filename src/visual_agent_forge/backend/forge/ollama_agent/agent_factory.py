from pathlib import Path
from typing import Any

from pydantic import BaseModel

from visual_agent_forge.backend.core import agent_loader
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.core import skill_loader
from visual_agent_forge.backend.forge.ollama_agent import ReActOrchestrator
from visual_agent_forge.backend.forge.ollama_agent.system_prompt_builder import (
    SystemPromptBuilder,
)
from visual_agent_forge.backend.forge.tools import resolve_tools
from visual_agent_forge.backend.forge.tools.tool_executor import ToolExecutor
from visual_agent_forge.schemas.models import CLOUD_SETTING, is_cloud_model
from visual_agent_forge.backend.schemas.agent_files import AgentConfig
from visual_agent_forge.config import settings


class CloudModelNotAllowedError(ValueError):
    """The agent uses an Ollama cloud model and the project does not allow them."""


class AgentFactory:
    """Factory responsible for instantiating ReActOrchestrator runtimes

    by resolving agent definitions (AGENT.md), assigned tools, and skill
    prompts.
    """

    def __init__(self, project_dir: Path | None = None) -> None:
        """ :param project_dir: Optional path to the active project workspace

        used to resolve local project resources (e.g., project-specific
        skills).
        """
        self.project_dir = project_dir

    def _preloaded_skills(self, agent: AgentConfig) -> list[str]:
        """The profiles of the agent's skills if it preloads them. Not with
        skills: ['*'] (every skill in every call) and not for skills that
        are missing (logged; the agent still runs)."""
        if not (agent.preload_skills and self.project_dir and agent.skills):
            return []
        if "*" in agent.skills:
            logger.warning(f"Agent '{agent.name}': preload_skills needs a list of skills, not '*'; ignored.")
            return []
        skills_dir = self.project_dir / settings.SKILLS_DIRNAME
        profiles = []
        for name in agent.skills:
            try:
                profiles.append(skill_loader.load_skill_profile(name, skills_dir, agent.skills))
            except Exception as err:
                logger.warning(f"Agent '{agent.name}': cannot preload skill '{name}': {err}")
        return profiles

    def create_from_file(
        self,
        agent_file_path: Path,
        tool_context: dict[str, Any] | None = None,
        response_format: dict[str, Any] | type[BaseModel] | None = None,
        job_id: str | None = None,
        agent_id: str | None = None,
        task_id: str | None = None,
        flow_id: str | None = None,
        allow_cloud: bool = True,
    ) -> ReActOrchestrator:
        """Loads an AGENT.md specification and constructs a clean, fully initialized

        ReActOrchestrator instance with tracing metadata attached.
        """
        # Parse the AGENT.md file into a structured AgentConfig
        agent: AgentConfig = agent_loader.load_from_file(agent_file_path)
        if is_cloud_model(agent.model) and not allow_cloud:
            raise CloudModelNotAllowedError(
                f"Agent '{agent.name}' uses the cloud model '{agent.model}', but cloud models are "
                f"disabled for this project. Set {CLOUD_SETTING}=true in the project's .env to "
                "allow them (prompts to this agent then leave this machine)."
            )

        # Resolve requested tool names into executable Callables and instantiate ToolExecutor
        callables = resolve_tools(agent.tools)
        tool_executor = ToolExecutor(tools=callables) if callables else None

        # Get the summary of the selected skills for the system prompt
        skills_summary = []
        if self.project_dir and agent.skills:
            skills_dir = self.project_dir / settings.SKILLS_DIRNAME
            skills_list = agent.skills
            if skills_list and skills_list[0] == "*":
                skills_list = skill_loader.get_available_skills(skills_dir)
            skills_summary = skill_loader.get_skills_summary(
                skills_list, skills_dir
            )

        # Build pure static system instructions (Agent identity + injected skills)
        system_instructions = SystemPromptBuilder.build_prompt(
            base_prompt=agent.system_prompt,
            skills_list=skills_summary,
            max_tool_turns=agent.max_tool_turns,
            preloaded=self._preloaded_skills(agent),
            can_load_skills="load_skill_profile" in (tool_executor.registry if tool_executor else {}),
        )

        # Fallback for agent_id if not explicitly provided in call
        resolved_agent_id = agent_id or agent.name

        # An agent that delegates learns the project's agents (it would
        # otherwise name agents from its prompt that the project may lack)
        if self.project_dir and tool_executor and "run_sub_agent" in tool_executor.registry:
            others = agent_loader.delegates(self.project_dir, exclude=resolved_agent_id)
            if others:
                system_instructions = (
                    system_instructions.rstrip()
                    + "\n\n## Agents you can delegate to (run_sub_agent)\n\n"
                    + "\n".join(others) + "\n"
                )

        # The skill tools only load skills assigned to this agent; sensitive
        # tools follow the agent's approval lists (see ToolExecutor)
        tool_context = {
            **(tool_context or {}),
            "_allowed_skills": list(agent.skills or []),
            "_approval_policy": {
                "require": list(agent.approval_required or []),
                "auto": list(agent.auto_approve or []),
            },
        }

        # Instantiate and return the ReActOrchestrator object
        return ReActOrchestrator(
            model=agent.model,
            system_instructions=system_instructions,
            max_tool_turns=agent.max_tool_turns,
            options=agent.options.model_dump(exclude_none=True),
            tool_executor=tool_executor,
            response_format=response_format,
            tool_context=tool_context,
            include_thinking_history=agent.include_thinking_history,
            job_id=job_id,
            agent_id=resolved_agent_id,
            task_id=task_id,
            flow_id=flow_id,
        )