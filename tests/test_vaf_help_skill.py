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


def test_trico_answers_questions_about_vaf_from_the_docs():
    """He is where users ask "how do I …" first (release test plan E)."""
    from visual_agent_forge.backend.core import agent_loader

    trico = agent_loader.load_from_file(agent_loader.BUILTIN_AGENTS_DIR / "trico.md")
    assert "vaf_help" in trico.skills
    assert {"load_skill_profile", "load_skill_resource"} <= set(trico.tools)



def test_trico_searches_the_knowledge_base_but_delegates_reading():
    """One search for a quick fact; reading documents goes to vaf_knowledge_analyzer
    (its tools' descriptions stay out of every Trico call)."""
    from visual_agent_forge.backend.core import agent_loader

    trico = agent_loader.load_from_file(agent_loader.BUILTIN_AGENTS_DIR / "trico.md")
    knowledge = {t for t in trico.tools if t.startswith("knowledge_")}
    # knowledge_add files a source (after approval), knowledge_list_files
    # lists the files with their sources, knowledge_move sorts them into
    # folders (after approval): none reads a document
    assert knowledge == {"knowledge_search", "knowledge_add", "knowledge_list_files", "knowledge_move"}
    assert "delegate_knowledge" in trico.skills
    assert "run_sub_agent" in trico.tools


def test_every_section_fits_one_read():
    """A local model reads a long page by its outline, then one section: a
    section whose own text (before its first sub-heading) is longer than
    one read cannot be read at all. Trico loaded the whole page on flows
    (16,000 tokens) to answer from 600 of them."""
    too_long = []
    for page in sorted(DOCS.rglob("*.md")):
        lines = page.read_text(encoding="utf-8").splitlines()
        headings = skill_loader._headings(lines)
        for position, (line, _, title) in enumerate(headings):
            end = skill_loader._end(headings, position, len(lines))
            own_end = next((h[0] for h in headings[position + 1:] if h[0] < end), end)
            size = len("\n".join(lines[line:own_end]))
            if size > skill_loader.MAX_READ_CHARS:
                too_long.append(f"{page.relative_to(DOCS)} § {title}: {size:,} characters")
    assert not too_long, f"Give these sections ### headings: {too_long}"


def test_a_long_page_comes_as_its_outline_then_by_section(skills_dir):
    outline = skill_loader.load_skill_resource("vaf_help", "concepts/flows.md", skills_dir)
    assert outline.startswith("Outline of [vaf_help -> concepts/flows.md]")
    assert len(outline) < skill_loader.MAX_READ_CHARS
    assert "    - Build a flow (~" in outline  # with its size, under its parent
    assert "Its beginning:\n\n# Flows" in outline  # the intro is in no section
    assert "def " not in outline  # '#' comments in code blocks are no headings

    section = skill_loader.load_skill_resource("vaf_help", "concepts/flows.md", skills_dir, section="build a FLOW")
    assert section.startswith("Loaded Skill Resource [vaf_help -> concepts/flows.md § Build a flow]:\n\n### Build a flow")
    assert "### Trial run" not in section  # ends at the next heading of its level
    # A part of a title is enough when only one title has it
    assert "## Inputs" in skill_loader.load_skill_resource("vaf_help", "concepts/flows.md", skills_dir, section="inputs")


def test_a_section_that_is_too_long_comes_as_its_outline(skills_dir):
    part = skill_loader.load_skill_resource("vaf_help", "README.md", skills_dir, section="Recent changes")
    assert part.startswith("Outline of [vaf_help -> README.md § Recent changes]")
    assert re.search(r"\n- 20\d\d-\d\d-\d\d \(~", part)


@pytest.mark.parametrize("section, message, offered", [
    ("Nowhere", "is no section", "Walkthrough"),  # all sections to choose from
    ("Flow", "matches several", "Build a flow"),  # the ones it matches
])
def test_a_section_must_name_one_heading(skills_dir, section, message, offered):
    with pytest.raises(ValueError, match=message) as error:
        skill_loader.load_skill_resource("vaf_help", "concepts/flows.md", skills_dir, section=section)
    assert offered in str(error.value)


def test_headings_in_nested_code_blocks_are_none():
    lines = ["# Page", "````markdown", "```python", "# a comment", "```", "# not a heading", "````", "## Real"]
    assert [title for _, _, title in skill_loader._headings(lines)] == ["Page", "Real"]
