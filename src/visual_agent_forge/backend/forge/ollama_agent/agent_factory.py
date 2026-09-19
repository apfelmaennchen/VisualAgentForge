from pathlib import Path
from typing import Any

from pydantic import BaseModel

from visual_agent_forge.backend.core.agent_loader import AgentLoader
from visual_agent_forge.backend.core.skill_loader import SkillLoader
from visual_agent_forge.backend.forge.ollama_agent import ReActOrchestrator
from visual_agent_forge.backend.forge.ollama_agent.system_prompt_builder import (
    SystemPromptBuilder,
)
from visual_agent_forge.backend.forge.tools import resolve_tools
from visual_agent_forge.backend.forge.tools.tool_executor import ToolExecutor
from visual_agent_forge.backend.schemas.agents import AgentConfig
from visual_agent_forge.config import settings


class AgentFactory:
    """
    Factory responsible for instantiating MultiTurnAgentOrchestrator runtimes
    by resolving agent definitions (AGENT.md), assigned tools, and skill prompts.
    """

    def __init__(self, project_dir: Path | None = None):
        """
        :param project_dir: Optional path to the active project workspace
                            used to resolve local project resources (e.g., project-specific skills).
        """
        self.project_dir = project_dir

    def create_from_file(
            self,
            agent_file_path: Path,
            tool_context: dict[str, Any] | None = None,
            response_format: dict[str, Any] | type[BaseModel] | None = None,
    ) -> ReActOrchestrator:
        """
        Loads an AGENT.md specification and constructs a clean, fully initialized
        MultiTurnAgentOrchestrator instance without embedding transient user tasks.
        """
        # Parse the AGENT.md file into a structured AgentSpec
        agent: AgentConfig = AgentLoader.load_from_file(agent_file_path)

        # Resolve requested tool names into executable Callables and instantiate the ToolExecutor
        callables = resolve_tools(agent.tools)
        tool_executor = ToolExecutor(tools=callables) if callables else None

        # Get the summary of the selected skills for the system prompt
        skills_dir = self.project_dir / settings.SKILLS_DIRNAME
        skills_summary = []
        if agent.skills:
            skills_list = agent.skills
            if skills_list[0] == "*":
                skills_list = SkillLoader.get_available_skills(skills_dir)
            skills_summary = SkillLoader.get_skills_summary(skills_list, skills_dir)

        # Build pure static system instructions (Agent identity + injected skills)
        system_instructions = SystemPromptBuilder.build_prompt(
            base_prompt=agent.system_prompt,
            skills_list=skills_summary,
            max_tool_turns=agent.max_tool_turns
        )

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
        )