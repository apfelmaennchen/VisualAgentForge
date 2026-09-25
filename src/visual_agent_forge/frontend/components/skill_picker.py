"""
Visual Agent Forge - Skill picker
=================================
The agent inspector's help for the `skills:` field: the project's skills and
the built-in ones with their description, tags and the tools they use;
expanded, the start of their instructions (GET /api/v1/skills). The dialog
itself is the shared ChoicePicker.
"""

from __future__ import annotations

from nicegui import ui

from visual_agent_forge.frontend.components.choice_picker import (
    ALL,
    Badge,
    ChoicePicker,
    PickItem,
    first_sentence,
)
from visual_agent_forge.schemas.skills import SkillSummary

__all__ = ["ALL", "SkillPicker", "skill_item"]

PROJECT, BUILTIN = "Project skills", "Built-in skills"


def skill_item(skill: SkillSummary) -> PickItem:
    badges = [Badge(tag, "primary") for tag in skill.tags[:4]]
    if skill.tools:
        badges.append(Badge(f"{len(skill.tools)} tool{'s' if len(skill.tools) != 1 else ''}", "grey-6",
                            "Uses: " + ", ".join(skill.tools)))
    return PickItem(
        name=skill.name,
        group=BUILTIN if skill.builtin else PROJECT,
        summary=first_sentence(skill.description),
        search_text=" ".join([skill.description, *skill.tags, *skill.tools]),
        badges=badges,
        details=lambda: _details(skill),
    )


def _details(skill: SkillSummary) -> None:
    ui.label(skill.description).classes("text-xs text-slate-700 whitespace-pre-wrap")
    facts = [f"Version {skill.version}", ("built into VAF" if skill.builtin else f"skills/{skill.file_path}")]
    if skill.tools:
        facts.append("Uses tools: " + ", ".join(skill.tools))
    ui.label(" · ".join(facts)).classes("text-xs text-slate-500")
    if skill.preview:
        ui.markdown(skill.preview).classes(
            "w-full text-xs text-slate-700 bg-slate-50 border border-slate-200 rounded-md p-2 "
            "max-h-64 overflow-y-auto break-words "
            "[&_h1]:text-sm [&_h1]:font-bold [&_h1]:my-1 [&_h2]:text-xs [&_h2]:font-bold [&_h2]:my-1 "
            "[&_h3]:text-xs [&_h3]:font-bold [&_h3]:my-1"
        )


class SkillPicker(ChoicePicker):
    def __init__(self, skills: list[SkillSummary]):
        # Project skills first: they are what the user made for this project
        ordered = sorted(skills, key=lambda s: (s.builtin, s.name.lower()))
        super().__init__(
            [skill_item(s) for s in ordered],
            title="Skills of this agent",
            icon="extension",
            noun="skills",
            hint="An agent sees the name and description of its skills and loads a skill's "
            "instructions when a task needs them. Fewer skills keep small models focused.",
            filter_placeholder="Filter, e.g. 'report', 'mail', a tag",
        )
