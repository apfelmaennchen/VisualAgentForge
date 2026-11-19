"""read_file: any document the knowledge base reads, as text; path rules;
a chat gets it in pieces, a flow all of it."""

import pytest

from tool_helpers import run_tool, workbench  # noqa: F401
from visual_agent_forge.backend.forge.tools.library import file_read_tool
from visual_agent_forge.backend.forge.tools.library.file_read_tool import read_file

MEETING = "Clara: Guten Morgen.\n\nAnna: Ich schicke das Angebot bis Freitag.\n"


@pytest.fixture
def files(workbench):
    own = workbench.root / "s1" / "child"
    own.mkdir(parents=True, exist_ok=True)
    (own / "meeting.txt").write_text(MEETING, encoding="utf-8")
    (own / "notes.html").write_text("<h1>Notizen</h1><p>Ben testet das Backup.</p>", encoding="utf-8")
    (own / "image.png").write_bytes(b"\x89PNG")
    (workbench.root / "s2").mkdir(parents=True, exist_ok=True)
    (workbench.root / "s2" / "foreign.txt").write_text("secret", encoding="utf-8")
    (workbench.outside / "outside.txt").write_text("secret", encoding="utf-8")
    manuals = workbench.project.knowledge_dir / "manuals"
    manuals.mkdir(parents=True, exist_ok=True)
    (manuals / "guide.md").write_text("# Guide\n\nStep one.\n", encoding="utf-8")
    return workbench


def test_a_text_file_and_a_converted_one(files):
    text = run_tool(read_file, files.project, file_path="meeting.txt")
    assert not text.is_error and "Anna: Ich schicke das Angebot" in text
    assert "workbench/s1/child/meeting.txt" in text and str(files.root) not in text
    html = run_tool(read_file, files.project, file_path="notes.html")
    assert "# Notizen" in html and "Ben testet das Backup." in html  # converted to Markdown


def test_json_and_yaml_are_read_as_they_are(files):
    own = files.root / "s1" / "child"
    session = '{"session_id": "trico", "messages": [{"role": "user", "content": "## not a heading here"}]}'
    (own / "session_trico.json").write_text(session, encoding="utf-8")
    (own / "plan.yaml").write_text("steps:\n  - read\n", encoding="utf-8")
    result = run_tool(read_file, files.project, file_path="session_trico.json")
    assert not result.is_error and session in result
    flow = run_tool(read_file, files.project, file_path="plan.yaml", json_output=True)
    assert flow.data == "steps:\n  - read\n"


def test_the_knowledge_folder_is_readable(files):
    result = run_tool(read_file, files.project, file_path="manuals/guide.md")
    assert not result.is_error and "Step one." in result


@pytest.mark.parametrize("path", ["../../s2/foreign.txt", "s2/foreign.txt", "{outside}/outside.txt"])
def test_other_sessions_and_outside_are_blocked(files, path):
    result = run_tool(read_file, files.project, file_path=path.format(outside=files.outside))
    assert result.is_error and "not found" in result


def test_a_type_it_cannot_read(files):
    assert "Unsupported file type" in run_tool(read_file, files.project, file_path="image.png")


def test_a_chat_reads_in_pieces_a_flow_gets_all(files, monkeypatch):
    monkeypatch.setattr(file_read_tool, "DEFAULT_CHARS", 20)
    first = run_tool(read_file, files.project, file_path="meeting.txt")
    assert "characters 0 to 20" in first and "call read_file again with start=20" in first
    assert "Angebot" not in first
    rest = run_tool(read_file, files.project, file_path="meeting.txt", start=20)
    assert "characters 20 to 40" in rest
    flow = run_tool(read_file, files.project, file_path="meeting.txt", json_output=True)
    assert flow.data == MEETING  # whole: a flow must not go on with part of the file unseen
    assert "past its end" in run_tool(read_file, files.project, file_path="meeting.txt", start=10_000)


BLUEPRINT = """# Blueprint

Intro text.

## Goal

Grow the shop.

### Numbers

Sales 120.

```python
# not a heading
```

## Costs

Rent 900.

## Notes

First notes.

## Notes

Second notes.
"""


def test_the_piece_follows_the_agents_context():
    assert file_read_tool.piece_chars(32768) == 28_672
    assert file_read_tool.piece_chars(4096) == 4_000  # at least
    assert file_read_tool.piece_chars(262144) == 48_000  # at most
    assert file_read_tool.piece_chars(0) == file_read_tool.DEFAULT_CHARS  # outside a chat


def test_headings_and_their_sections():
    found = file_read_tool.headings(BLUEPRINT)
    assert [(h.level, h.title) for h in found] == [
        (1, "Blueprint"), (2, "Goal"), (3, "Numbers"), (2, "Costs"), (2, "Notes"), (2, "Notes")]
    goal = found[1]
    assert BLUEPRINT[goal.start:goal.end].startswith("## Goal") and "Sales 120" in BLUEPRINT[goal.start:goal.end]
    assert "Rent" not in BLUEPRINT[goal.start:goal.end]


@pytest.fixture
def blueprint(files):
    (files.root / "s1" / "child" / "blueprint.md").write_text(BLUEPRINT, encoding="utf-8")
    return files


def test_a_long_file_starts_with_its_outline(blueprint, monkeypatch):
    monkeypatch.setattr(file_read_tool, "DEFAULT_CHARS", 40)
    first = run_tool(read_file, blueprint.project, file_path="blueprint.md")
    assert "Outline (read a part with section='<heading>' or start=<character>)" in first
    assert "  - Goal · characters" in first and "    - Numbers · characters" in first
    later = run_tool(read_file, blueprint.project, file_path="blueprint.md", start=40)
    assert "Outline" not in later
    monkeypatch.setattr(file_read_tool, "DEFAULT_CHARS", 10_000)
    assert "Outline" not in run_tool(read_file, blueprint.project, file_path="blueprint.md")  # fits: no outline


def test_a_section_by_its_heading(blueprint):
    goal = run_tool(read_file, blueprint.project, file_path="blueprint.md", section="goal")
    assert "section 'Goal'" in goal and "Grow the shop" in goal and "Sales 120" in goal and "Rent" not in goal
    costs = run_tool(read_file, blueprint.project, file_path="blueprint.md", section="## Cos")
    assert "Rent 900" in costs and "Notes" not in costs.split(":", 1)[1]
    # A heading the file has twice: the first at or after start
    second = BLUEPRINT.index("Second") - 12
    notes = run_tool(read_file, blueprint.project, file_path="blueprint.md", section="Notes", start=second)
    assert "Second notes" in notes and "First notes" not in notes
    flow = run_tool(read_file, blueprint.project, file_path="blueprint.md", section="Costs", json_output=True)
    assert flow.data == "## Costs\n\nRent 900.\n\n"


def test_a_section_the_file_does_not_have(blueprint):
    result = run_tool(read_file, blueprint.project, file_path="blueprint.md", section="Budget")
    assert result.is_error and "no heading is 'Budget'" in result and "- Costs · characters" in result
    flat = run_tool(read_file, blueprint.project, file_path="meeting.txt", section="Anna")
    assert flat.is_error and "has no headings" in flat
