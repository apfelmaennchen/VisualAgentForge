"""How an agent's skills reach its system prompt: the list (also without
the {{ formatted_skills }} placeholder) and preloaded skills."""

from flow_helpers import make_project
from visual_agent_forge.backend.forge.ollama_agent.agent_factory import AgentFactory
from visual_agent_forge.backend.forge.ollama_agent.system_prompt_builder import SystemPromptBuilder
from visual_agent_forge.config import settings
from visual_agent_forge.frontend.components.agent_inspector import preload_hint

SKILLS = ["- Name: report\n  Description: Writes reports."]


def test_list_goes_to_the_placeholder_or_is_appended():
    with_placeholder = SystemPromptBuilder.build_prompt("Help.\nSkills: {{ formatted_skills }}\nEnd.", SKILLS)
    assert with_placeholder.index("Name: report") < with_placeholder.index("End.")
    assert "## Available skills" not in with_placeholder

    appended = SystemPromptBuilder.build_prompt("Help.", SKILLS)
    assert appended.startswith("Help.") and "## Available skills" in appended
    assert "load_skill_profile" in appended and "Name: report" in appended
    assert "cannot load skills" in SystemPromptBuilder.build_prompt("Help.", SKILLS, can_load_skills=False)
    assert SystemPromptBuilder.build_prompt("Help.", []) == "Help."


def test_preloaded_profiles_replace_the_list():
    prompt = SystemPromptBuilder.build_prompt("Help.", SKILLS, preloaded=["Loaded Skill Profile [report]:\n\n1. Do it."])
    assert "## Your skills" in prompt and "1. Do it." in prompt and "## Available skills" not in prompt


def write_agent(project, name, skills, preload=True, tools='["load_skill_profile"]'):
    project.agents_dir.mkdir(parents=True, exist_ok=True)
    (project.agents_dir / f"{name}.md").write_text(
        f"---\nname: {name}\nmodel: m\ntools: {tools}\nskills: {skills}\npreload_skills: {str(preload).lower()}\n---\nWork.\n",
        encoding="utf-8",
    )
    return project.agents_dir / f"{name}.md"


def test_factory_preloads_listed_skills_but_not_all(tmp_path):
    project = make_project(tmp_path)
    folder = tmp_path / settings.SKILLS_DIRNAME / "report"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text("---\nname: report\ndescription: Writes reports.\n---\n1. Read the sheet.\n")
    (folder / "template.md").write_text("# Report")
    factory = AgentFactory(project_dir=tmp_path)

    preloaded = factory.create_from_file(write_agent(project, "a", '["report", "missing"]')).system_instructions
    assert "## Your skills" in preloaded and "1. Read the sheet." in preloaded and "template.md" in preloaded

    listed = factory.create_from_file(write_agent(project, "b", '["report"]', preload=False)).system_instructions
    assert "## Available skills" in listed and "1. Read the sheet." not in listed

    everything = factory.create_from_file(write_agent(project, "c", '["*"]')).system_instructions
    assert "1. Read the sheet." not in everything and "## Available skills" in everything


def test_inspector_hint():
    agent = "---\nname: a\nskills: {skills}\npreload_skills: {preload}\n---\nx\n"
    assert "not '*'" in preload_hint(agent.format(skills='["*"]', preload="true"))
    assert "no skills" in preload_hint(agent.format(skills="[]", preload="true"))
    assert preload_hint(agent.format(skills='["report"]', preload="true")) == ""
    assert preload_hint(agent.format(skills='["*"]', preload="false")) == ""


def test_a_preloaded_skill_is_not_loaded_again(tmp_path):
    """Its instructions are in the system prompt: load_skill_profile says so
    in one line instead of adding them again (a model loaded preloaded
    skills 25 times in one build, until the context ran out)."""
    project = make_project(tmp_path)
    folder = tmp_path / settings.SKILLS_DIRNAME / "report"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text("---\nname: report\ndescription: Writes reports.\n---\n1. Read the sheet.\n")
    factory = AgentFactory(project_dir=tmp_path)

    preloading = factory.create_from_file(write_agent(project, "a", '["report"]',
                                                      tools='["load_skill_profile"]'))
    assert preloading.tool_context["_preloaded_skills"] == ["report"]
    again = preloading.tool_executor.execute("load_skill_profile", {"skill_name": "Report"},
                                             execution_context={**preloading.tool_context, "_project": project})
    assert "already in your system prompt" in again and "1. Read the sheet." not in again

    listing = factory.create_from_file(write_agent(project, "b", '["report"]', preload=False))
    assert listing.tool_context["_preloaded_skills"] == []
    loaded = listing.tool_executor.execute("load_skill_profile", {"skill_name": "report"},
                                           execution_context={**listing.tool_context, "_project": project})
    assert "1. Read the sheet." in loaded
