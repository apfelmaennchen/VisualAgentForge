"""The built-in vaf_help skill: its files are the docs/ pages, so it stays current
as long as every page is in its page map and shipped in the wheel."""

import re
import tomllib
from pathlib import Path

import pytest

from visual_agent_forge.backend.core import skill_loader
from visual_agent_forge.backend.core.skill_loader import BUILTIN_SKILLS_DIR, SkillNotFoundError

REPO = Path(__file__).resolve().parents[1]
DOCS = REPO / "docs"
SKILL_MD = BUILTIN_SKILLS_DIR / "vaf_help" / "SKILL.md"
WHEEL_DEST = "visual_agent_forge/builtin_skills/vaf_help/docs"


def doc_pages() -> set[str]:
    return {p.relative_to(DOCS).as_posix() for p in DOCS.rglob("*.md")}


def mapped_pages() -> set[str]:
    return set(re.findall(r"\|\s*`([\w./-]+\.md)`\s*\|", SKILL_MD.read_text(encoding="utf-8")))


def test_every_docs_page_is_in_the_page_map():
    missing = sorted(doc_pages() - mapped_pages())
    assert not missing, f"Add these pages to the page map in {SKILL_MD}: {missing}"


def test_every_mapped_page_exists():
    stale = sorted(mapped_pages() - doc_pages())
    assert not stale, f"The page map in {SKILL_MD} names missing pages: {stale}"


def test_every_page_is_shipped_in_the_wheel():
    config = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    shipped = config["tool"]["hatch"]["build"]["targets"]["wheel"]["force-include"]
    for page in sorted(doc_pages()):
        top = page.split("/")[0]
        source = f"docs/{top}"
        assert shipped.get(source) == f"{WHEEL_DEST}/{top}", (
            f"docs/{page} is not packaged: add '\"{source}\" = \"{WHEEL_DEST}/{top}\"' to "
            "[tool.hatch.build.targets.wheel.force-include] in pyproject.toml"
        )


@pytest.fixture
def skills_dir(tmp_path):
    folder = tmp_path / "skills" / "reporting"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text("---\nname: reporting\n---\nWrite reports.\n")
    return tmp_path / "skills"


def test_offered_in_every_project_next_to_its_skills(skills_dir):
    skills = {s.name: s.builtin for s in skill_loader.list_skills_in_project(skills_dir)}
    assert skills == {"reporting": False, "vaf_help": True, "skill_authoring": True, "task_authoring": True, "agent_authoring": True, "flow_authoring": True, "run_flows": True}
    assert "vaf_help" in skill_loader.get_available_skills(skills_dir)  # agents with skills: ["*"]


def test_a_project_skill_overrides_the_builtin_one(skills_dir):
    own = skills_dir / "vaf_help"
    own.mkdir()
    (own / "SKILL.md").write_text("---\nname: vaf_help\n---\nOur own help.\n")
    skills = [s for s in skill_loader.list_skills_in_project(skills_dir) if s.name == "vaf_help"]
    assert len(skills) == 1 and not skills[0].builtin
    assert "Our own help." in skill_loader.load_skill_profile("vaf_help", skills_dir)


def test_profile_lists_the_pages_and_pages_load(skills_dir):
    profile = skill_loader.load_skill_profile("vaf_help", skills_dir)
    assert "## Page map" in profile and "  - reference/cli.md" in profile
    assert ".png" not in profile  # images are not offered
    page = skill_loader.load_skill_resource("vaf_help", "reference/cli.md", skills_dir)
    assert "# The `vaf` command" in page


@pytest.mark.parametrize("path", ["../SKILL.md", "../../../pyproject.toml", "/etc/passwd", "img/chat-approval.png"])
def test_only_the_pages_can_be_read(skills_dir, path):
    with pytest.raises((PermissionError, FileNotFoundError, ValueError)):
        skill_loader.load_skill_resource("vaf_help", path, skills_dir)


def test_agent_skill_limits_apply_to_builtin_skills(skills_dir):
    with pytest.raises(SkillNotFoundError, match="Available: reporting"):
        skill_loader.load_skill_profile("vaf_help", skills_dir, allowed=["reporting"])


def test_rufus_answers_questions_about_vaf_from_the_docs():
    """He is where users ask "how do I …" first (release test plan E)."""
    from visual_agent_forge.backend.core import agent_loader

    rufus = agent_loader.load_from_file(agent_loader.BUILTIN_AGENTS_DIR / "rufus.md")
    assert "vaf_help" in rufus.skills
    assert {"load_skill_profile", "load_skill_resource"} <= set(rufus.tools)



def test_rufus_searches_the_knowledge_base_but_delegates_reading():
    """One search for a quick fact; reading documents goes to vaf_knowledge_analyzer
    (its tools' descriptions stay out of every Rufus call)."""
    from visual_agent_forge.backend.core import agent_loader

    rufus = agent_loader.load_from_file(agent_loader.BUILTIN_AGENTS_DIR / "rufus.md")
    knowledge = {t for t in rufus.tools if t.startswith("knowledge_")}
    # knowledge_add files a source (after approval), it reads nothing
    assert knowledge == {"knowledge_search", "knowledge_add"} and "delegate_knowledge" in rufus.skills
    assert "run_sub_agent" in rufus.tools
