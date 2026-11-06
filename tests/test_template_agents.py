"""The template's agents, skills and tasks fit together: every tool an agent
or skill names exists, every skill an agent lists is found, every task
loads. A typo there is silent at run time (unknown names are skipped)."""

from pathlib import Path

import pytest

from visual_agent_forge.backend.core import agent_loader, skill_loader, task_loader
from visual_agent_forge.backend.forge.tools import get_all_tools_map
from visual_agent_forge.config import settings

TEMPLATE = Path(settings.TEMPLATES_DIR)
SKILLS_DIR = TEMPLATE / "skills"
# The template's agents and the built-in ones (Trico, vaf_builder)
AGENTS = sorted((TEMPLATE / "agents").rglob("*.md")) + sorted(agent_loader.BUILTIN_AGENTS_DIR.glob("*.md"))


@pytest.mark.parametrize("path", AGENTS, ids=lambda p: p.stem)
def test_agents_name_existing_tools_and_skills(path):
    agent = agent_loader.load_from_file(path)
    tools = get_all_tools_map()
    assert [t for t in agent.tools or [] if t not in tools and t not in ("*", "all", "default-tools")] == []
    known = set(skill_loader.get_available_skills(SKILLS_DIR))
    assert [s for s in agent.skills or [] if s != "*" and s not in known] == []


def test_skills_name_existing_tools_and_their_folder():
    """Name = folder: one name for a skill, in agent files, docs and the
    model's skill list (two names confuse small models)."""
    tools = get_all_tools_map()
    for skill in skill_loader.list_skills_in_project(SKILLS_DIR):
        assert [t for t in skill.skill_md.tools if t not in tools] == [], skill.name
        if not skill.builtin:
            assert skill.name == Path(skill.file_path).parent.name


def test_tasks_load():
    for path in sorted((TEMPLATE / "tasks").rglob("*.md")):
        task = task_loader.load_from_file(path)
        assert task.name, path.name


def test_email_manager_extends_itself_with_skills():
    """A slim agent that loads one skill per job: it can load them, and each
    skill's tools are the agent's (a skill naming a tool the agent lacks
    would send it into a dead end)."""
    agent = agent_loader.load_from_file(TEMPLATE / "agents" / "email_manager.md")
    assert "load_skill_profile" in agent.tools and not agent.preload_skills
    skills = {s.name: s for s in skill_loader.list_skills_in_project(SKILLS_DIR)}
    for name in agent.skills:
        assert set(skills[name].skill_md.tools) <= set(agent.tools), name


def test_every_delegation_has_a_skill():
    """No sub-agent without a skill: the agents skills name exist, and every
    agent that lists run_sub_agent has a skill naming at least one agent."""
    known = {p.stem for p in (TEMPLATE / "agents").rglob("*.md")} | set(agent_loader.builtin_agent_ids())
    skills = {s.name: s for s in skill_loader.list_skills_in_project(SKILLS_DIR)}
    for skill in skills.values():
        assert set(skill.skill_md.agents) <= known, skill.name
    for path in AGENTS:
        agent = agent_loader.load_from_file(path)
        if "run_sub_agent" in (agent.tools or []):
            covered = skill_loader.declared_agents(SKILLS_DIR, agent.skills or [])
            assert covered, f"{path.stem} can run_sub_agent but no skill of it names an agent"
