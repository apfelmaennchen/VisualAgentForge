from pathlib import Path
from typing import Any

from pydantic import BaseModel

from visual_agent_forge.backend.core import agent_loader
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.core import skill_loader
from visual_agent_forge.backend.forge.ollama_agent import ReActOrchestrator, thinking_history
from visual_agent_forge.backend.forge.ollama_agent.system_prompt_builder import (
    SystemPromptBuilder,
)
from visual_agent_forge.backend.forge.tools import resolve_tools
from visual_agent_forge.backend.forge.tools.tool_executor import OUTSIDE_CONTENT_RULE, ToolExecutor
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

    def _preloaded_skills(self, agent: AgentConfig) -> dict[str, str]:
        """The profiles of the agent's skills by name, if it preloads them.
        Not with skills: ['*'] (every skill in every call) and not for
        skills that are missing (logged; the agent still runs)."""
        if not (agent.preload_skills and self.project_dir and agent.skills):
            return {}
        if "*" in agent.skills:
            logger.warning(f"Agent '{agent.name}': preload_skills needs a list of skills, not '*'; ignored.")
            return {}
        skills_dir = self.project_dir / settings.SKILLS_DIRNAME
        profiles = {}
        for name in agent.skills:
            try:
                profiles[name] = skill_loader.load_skill_profile(name, skills_dir, agent.skills)
            except Exception as err:
                logger.warning(f"Agent '{agent.name}': cannot preload skill '{name}': {err}")
        return profiles

    def system_prompt(self, agent: AgentConfig, tool_executor: ToolExecutor | None, with_skills: bool = True,
                      task: bool = False) -> str:
        """The agent's system prompt as the model gets it: its text with the
        summaries of its skills (or their instructions, if preloaded), and
        the rule on outside content if a tool of it brings some or it runs
        a task (results and a task's block inputs come framed as data, see
        ToolExecutor and render_task_prompt). Without skills for measuring
        what they cost (agent_context)."""
        skills_summary = []
        if with_skills and self.project_dir and agent.skills:
            skills_dir = self.project_dir / settings.SKILLS_DIRNAME
            skills_list = agent.skills
            if skills_list and skills_list[0] == "*":
                skills_list = skill_loader.get_available_skills(skills_dir)
            skills_summary = skill_loader.get_skills_summary(
                skills_list, skills_dir
            )
        registry = tool_executor.registry if tool_executor else {}
        prompt = SystemPromptBuilder.build_prompt(
            base_prompt=agent.system_prompt,
            skills_list=skills_summary,
            max_tool_turns=agent.max_tool_turns,
            preloaded=list(self._preloaded_skills(agent).values()) if with_skills else [],
            can_load_skills="load_skill_profile" in registry,
        )
        if task or any(getattr(tool, "external_content", False) for tool in registry.values()):
            prompt = prompt.rstrip() + "\n\n" + OUTSIDE_CONTENT_RULE + "\n"
        return prompt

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
        system_instructions = self.system_prompt(agent, tool_executor, task=task_id is not None)

        # Fallback for agent_id if not explicitly provided in call
        resolved_agent_id = agent_id or agent.name

        # The skill tools only load skills assigned to this agent, and not
        # again the ones already in its system prompt; sensitive tools
        # follow the agent's approval lists (see ToolExecutor)
        tool_context = {
            **(tool_context or {}),
            "_allowed_skills": list(agent.skills or []),
            "_preloaded_skills": list(self._preloaded_skills(agent)),
            "_approval_policy": {
                "require": list(agent.approval_required or []),
                "auto": list(agent.auto_approve or []),
            },
        }

        keep_thinking, thinking_note = thinking_history.resolve(agent.include_thinking_history, agent.model)

        # Instantiate and return the ReActOrchestrator object
        return ReActOrchestrator(
            model=agent.model,
            system_instructions=system_instructions,
            max_tool_turns=agent.max_tool_turns,
            options=agent.options.model_dump(exclude_none=True),
            tool_executor=tool_executor,
            response_format=response_format,
            tool_context=tool_context,
            include_thinking_history=keep_thinking,
            thinking_history_note=thinking_note,
            job_id=job_id,
            agent_id=resolved_agent_id,
            task_id=task_id,
            flow_id=flow_id,
        )