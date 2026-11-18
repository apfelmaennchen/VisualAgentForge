"""write_text_file and edit_text_file: a draft that grows over time, kept
in the session's work folder; only text, never outside the session."""

import pytest

from tool_helpers import ESCAPES, run_tool, workbench  # noqa: F401
from visual_agent_forge.backend.forge.tools.library.file_write_tool import edit_text_file, write_text_file


def test_a_draft_is_written_and_then_edited_in_place(workbench):
    p = workbench.project
    saved = run_tool(write_text_file, p, session_id="trico", name="blueprint.md",
                     text="# Blueprint\n\n## Goals\n\nTo be written.\n")
    assert not saved.is_error and "workbench/trico/blueprint.md" in str(saved)
    target = workbench.root / "trico" / "blueprint.md"
    # Not replaced by accident
    again = run_tool(write_text_file, p, session_id="trico", name="blueprint.md", text="other")
    assert again.is_error and "edit_text_file" in str(again) and "Goals" in target.read_text()

    edited = run_tool(edit_text_file, p, session_id="trico", file_path="blueprint.md",
                      edits=[{"old": "To be  written.", "new": "Fewer manual steps."}],
                      insertions=[{"after": "", "text": "## Open questions\n\nWho reviews?"}],
                      json_output=True).data
    assert edited == {"path": "workbench/trico/blueprint.md", "applied": 2, "not_found": [],
                      "characters": len(target.read_text())}
    assert "Fewer manual steps." in target.read_text() and target.read_text().endswith("Who reviews?")

    missing = str(run_tool(edit_text_file, p, session_id="trico", file_path="blueprint.md",
                           edits=[{"old": "not in the file", "new": "x"}]))
    assert "Nothing changed" in missing and "Not found (edit): 'not in the file'" in missing


def test_only_text_and_never_a_shared_file(workbench):
    p = workbench.project
    assert run_tool(write_text_file, p, name="table.xlsx", text="x").is_error
    # A path is reduced to its file name in the session folder
    run_tool(write_text_file, p, session_id="s1", name="../../escape.md", text="x")
    assert not (workbench.root.parent / "escape.md").exists() and not (workbench.root / "escape.md").exists()
    # A file of the workbench root (shared): the edit is a copy in the session folder
    root = workbench.root / "root.txt"
    before = root.read_text()
    words = before.split()[0]
    result = str(run_tool(edit_text_file, p, session_id="s1", file_path="root.txt",
                          edits=[{"old": words, "new": "CHANGED"}]))
    assert root.read_text() == before and "stays as it was" in result
    assert (workbench.root / "s1" / "root.txt").read_text().startswith("CHANGED")


@pytest.mark.parametrize("path", ESCAPES)
def test_edit_reaches_no_other_session_and_nothing_outside(workbench, path):
    target = path.format(outside=workbench.outside)
    result = run_tool(edit_text_file, workbench.project, file_path=target,
                      edits=[{"old": "secret", "new": "changed"}])
    assert result.is_error or "Nothing changed" in str(result)
    assert (workbench.root / "s2" / "secret.txt").read_text() == "other session"
    assert "changed" not in (workbench.outside / "secret.txt").read_text()
    assert not (workbench.root / "s1" / "child" / "secret.txt").exists() or "changed" not in (
        workbench.root / "s1" / "child" / "secret.txt").read_text()
