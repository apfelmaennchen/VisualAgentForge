from jinja2.sandbox import SandboxedEnvironment

_ENV = SandboxedEnvironment()


class SystemPromptBuilder:
    """Generates structured system prompts for agents using Jinja2 templates."""

    @classmethod
    def build_prompt(
        cls,
        base_prompt: str,
        skills_list: list[str] | None = None,
        max_tool_turns: int = 1,
        preloaded: list[str] | None = None,
        can_load_skills: bool = True,
    ) -> str:
        """Injects available skills and execution parameters into the agent's base prompt.

        The skill list goes where the prompt has `{{ formatted_skills }}`; a
        prompt without the placeholder gets it appended, so an agent always
        learns about the skills it may use. `preloaded` are skill profiles
        (instructions and files) placed into the prompt as they are."""
        if not base_prompt or not base_prompt.strip():
            base_prompt = (
                "### SYSTEM PROMPT\n"
                "You are an AI agent capable of using tools to assist the user.\n"
                "Available skills: {{ formatted_skills }}\n"
                "Maximum tool turns allowed: {{ max_tool_turns }}"
            )

        # Format skills as a bulleted list or a clean single-line fallback
        if skills_list:
            formatted_skills = "\n" + "\n".join(f"- {skill}" for skill in skills_list)
        else:
            formatted_skills = " None"

        # Backwards compatibility: Convert legacy $var and single-brace {var} to Jinja2 {{ var }}
        template_str = base_prompt
        for key in ["max_tool_turns", "formatted_skills", "skills_list"]:
            template_str = template_str.replace(f"${key}", f"{{{{ {key} }}}}")
            template_str = template_str.replace(f"{{{key}}}", f"{{{{ {key} }}}}")

        # Sandboxed: an agent file may come from a model (the builder drafts them)
        template = _ENV.from_string(template_str)
        prompt = template.render(
            max_tool_turns=max_tool_turns,
            formatted_skills=formatted_skills,
            skills_list=formatted_skills,  # Alias to support both placeholder names
        )
        has_placeholder = any(key in template_str for key in ("formatted_skills", "skills_list"))
        if preloaded:
            prompt = prompt.rstrip() + "\n\n## Your skills\n\nFollow these instructions when a task calls for them.\n\n" + (
                "\n\n".join(profile.strip() for profile in preloaded)
            ) + "\n"
        elif skills_list and not has_placeholder:
            how = (
                "Load a skill's instructions with the tool `load_skill_profile` when a task needs it."
                if can_load_skills
                else "You cannot load skills (no `load_skill_profile` tool)."
            )
            prompt = prompt.rstrip() + f"\n\n## Available skills\n\n{how}\n{formatted_skills}\n"
        return prompt