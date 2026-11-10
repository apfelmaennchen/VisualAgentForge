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
    monkeypatch.setattr(file_read_tool, "CHAT_CHARS", 20)
    first = run_tool(read_file, files.project, file_path="meeting.txt")
    assert "characters 0 to 20" in first and "call read_file again with start=20" in first
    assert "Angebot" not in first
    rest = run_tool(read_file, files.project, file_path="meeting.txt", start=20)
    assert "characters 20 to 40" in rest
    flow = run_tool(read_file, files.project, file_path="meeting.txt", json_output=True)
    assert flow.data == MEETING  # whole: a flow must not go on with part of the file unseen
    assert "past its end" in run_tool(read_file, files.project, file_path="meeting.txt", start=10_000)
