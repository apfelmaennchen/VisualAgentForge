"""docs/reference/tools.md is generated from the tools' metadata and must be current."""

from pathlib import Path

from visual_agent_forge.backend.forge.tools import get_all_tools_map, get_tool_name
from visual_agent_forge.backend.forge.tools import reference

PAGE = Path(__file__).resolve().parents[1] / "docs" / "reference" / "tools.md"


def test_reference_page_is_current():
    assert PAGE.read_text(encoding="utf-8") == reference.render_markdown(), (
        "docs/reference/tools.md is out of date: run "
        "'uv run vaf tools --markdown > docs/reference/tools.md'"
    )


def test_every_parameter_is_described():
    """The model reads these descriptions too; an empty one is a bad prompt."""
    missing = [
        f"{get_tool_name(tool)}.{row['name']}"
        for tool in get_all_tools_map().values()
        for row in reference.parameters(tool)
        if not row["description"].strip()
    ]
    assert not missing, f"Parameters without a description: {missing}"


def test_conditional_approvals_are_explained():
    unexplained = [
        get_tool_name(tool) for tool in get_all_tools_map().values()
        if callable(getattr(tool, "requires_approval", False)) and not getattr(tool, "approval_note", None)
    ]
    assert not unexplained, f"Add approval_note=... to @ollama_tool of: {unexplained}"


def test_every_tool_has_an_area():
    others = [get_tool_name(t) for t in get_all_tools_map().values() if reference.area_of(t) == reference.OTHER_AREA]
    assert not others, f"Add the tool module to reference.AREAS: {others}"
