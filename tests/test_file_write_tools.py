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

    # A key edits do not know: an error, and the file stays as it was (it
    # lost four passages when a missing 'new' meant "delete")
    before = target.read_text()
    wrong = run_tool(edit_text_file, p, session_id="trico", file_path="blueprint.md",
                     edits=[{"old": "Fewer manual steps.", "new_text": "Less manual work."}])
    assert wrong.is_error and "'new_text'" in str(wrong) and "Nothing was changed." in str(wrong)
    assert target.read_text() == before


def test_replacing_keeps_the_old_version(workbench, monkeypatch):
    from visual_agent_forge.backend.forge.tools.library import file_write_tool

    p = workbench.project
    folder = workbench.root / "trico"
    old = "# Blueprint V1.5\n\n" + "Löhr method, question bank. " * 300
    run_tool(write_text_file, p, session_id="trico", name="blueprint.md", text=old)
    new = "# Blueprint V2\n\nScientific version."
    answer = str(run_tool(write_text_file, p, session_id="trico", name="blueprint.md", text=new, replace=True))
    backups = sorted(folder.glob("blueprint.*-*-*_*.md"))
    assert len(backups) == 1 and backups[0].read_text(encoding="utf-8") == old
    assert (folder / "blueprint.md").read_text(encoding="utf-8") == new
    assert f"it is kept as {backups[0].name}" in answer and "% shorter" in answer
    # The copy by name only: a workbench path would show the backup beside the chat as the draft
    assert f"workbench/trico/{backups[0].name}" not in answer
    same_size = run_tool(write_text_file, p, session_id="trico", name="blueprint.md", text=new + "!",
                         replace=True, json_output=True).data
    assert same_size["replaced"] and same_size["backup"].startswith("workbench/trico/blueprint.")
    fresh = run_tool(write_text_file, p, session_id="trico", name="notes.md", text="x", json_output=True).data
    assert fresh == {"path": "workbench/trico/notes.md", "characters": 1, "replaced": False, "backup": None}
    # Only the newest copies stay
    monkeypatch.setattr(file_write_tool, "KEPT_VERSIONS", 2)
    for n in range(3):
        run_tool(write_text_file, p, session_id="trico", name="blueprint.md", text=f"v{n}", replace=True)
    assert len(list(folder.glob("blueprint.*-*-*_*.md"))) == 2
    assert not list(folder.glob("blueprint_hybrid*"))  # another draft's name is not touched


def test_only_text_and_never_a_shared_file(workbench):
    p = workbench.project
    assert run_tool(write_text_file, p, name="table.xlsx", text="x").is_error
    # A path is an error, not reduced to the file name in silence
    for name in ("../../escape.md", "reports/escape.md", "reports\\escape.md"):
        result = run_tool(write_text_file, p, session_id="s1", name=name, text="x")
        assert result.is_error and "file name only" in str(result)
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


def test_the_markup_render_typst_keeps_is_read_and_edited(workbench):
    """render_typst says to change a document through its kept .typ with
    edit_text_file; that tool refused the type, so a correction meant
    writing the whole markup again."""
    from visual_agent_forge.backend.forge.tools.library.file_read_tool import read_file

    p = workbench.project
    kept = workbench.root / "trico" / "cat.typ"
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_text("// tail\n#bend((135, 157), (170, 162), (182, 125), (160, 108))\n", encoding="utf-8")
    assert "#bend((135, 157)" in str(run_tool(read_file, p, session_id="trico", file_path="cat.typ"))
    edited = run_tool(edit_text_file, p, session_id="trico", file_path="cat.typ",
                      edits=[{"old": "(160, 108)", "new": "(150, 100)"}], json_output=True).data
    assert edited["applied"] == 1 and kept.read_text().endswith("(150, 100))\n")


@pytest.mark.parametrize("name", ["drawing.svg", "data.xml", "table.csv", "config.toml", "paper.tex"])
def test_text_and_data_files_are_written(workbench, name):
    saved = run_tool(write_text_file, workbench.project, session_id="trico", name=name, text="<x/>")
    assert not saved.is_error and (workbench.root / "trico" / name).read_text() == "<x/>"


@pytest.mark.parametrize("name", ["run.py", "run.sh", "run.bat", "run.ps1", "page.html", "app.js"])
def test_scripts_and_html_are_not_written(workbench, name):
    """A file a model wrote from text of a web page or a mail must not run
    with the user's rights on a double click, or in the browser."""
    refused = run_tool(write_text_file, workbench.project, session_id="trico", name=name, text="x")
    assert refused.is_error and "no scripts or HTML" in str(refused)
    assert not (workbench.root / "trico" / name).exists()
