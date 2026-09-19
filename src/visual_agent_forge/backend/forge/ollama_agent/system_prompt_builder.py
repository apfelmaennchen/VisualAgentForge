from string import Template
from typing import List, Optional


class SystemPromptBuilder:
    """Generates structured system prompts for agents from Markdown templates."""

    @classmethod
    def build_prompt(
        cls,
        base_prompt: str,
        skills_list: Optional[List[str]] = None,
        max_tool_turns: int = 1,
    ) -> str:
        """
        Injects available skills and execution parameters into the agent's base prompt.
        """
        if not base_prompt or not base_prompt.strip():
            base_prompt = (
                "### SYSTEM PROMPT\n"
                "You are an AI agent capable of using tools to assist the user.\n"
                "Available skills: $formatted_skills\n"
                "Maximum tool turns allowed: $max_tool_turns"
            )

        # Format skills as a bulleted list or a clean single-line fallback
        if skills_list:
            formatted_skills = "\n" + "\n".join(f"- {skill}" for skill in skills_list)
        else:
            formatted_skills = " None"

        # Ensure backwards compatibility by converting legacy {var} syntax to $var
        template_str = base_prompt
        for key in ["max_tool_turns", "formatted_skills", "skills_list"]:
            template_str = template_str.replace(f"{{{key}}}", f"${key}")

        # Safely perform variable substitution (safe_substitute prevents KeyErrors for missing placeholders)
        tmpl = Template(template_str)
        return tmpl.safe_substitute(
            max_tool_turns=max_tool_turns,
            formatted_skills=formatted_skills,
            skills_list=formatted_skills,  # Alias to support both placeholder styles in templates
        )