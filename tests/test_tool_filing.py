"""Filing: move_file and list_files reach the project's own folders and the
session's files, never the folders that define what runs or anything
hidden, and never overwrite."""

from pathlib import Path

import pytest

from tool_helpers import run_tool, symlink, workbench  # noqa: F401  (fixture)
from visual_agent_forge.backend.forge.tools.library.file_manage_tool import list_files, move_file


@pytest.fixture
def project(workbench):  # noqa: F811
    root = Path(workbench.project.path)
    for rel, text in {"inbox/scan.pdf": "scan", "ablage/rechnungen/alt.pdf": "alt", "agents/a.md": "agent",
                      "knowledge/docs/b.txt": "b", ".env": "SECRET=1"}.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    return workbench


def move(wb, **args):
    return run_tool(move_file, wb.project, json_output=True, **args)


def test_a_file_of_the_session_is_filed_and_folders_are_created(project):
    result = move(project, source="c.txt", target_folder="ablage/briefe/2026")
    assert not result.is_error, result
    assert result.data == {"path": "ablage/briefe/2026/c.txt", "action": "moved",
                           "source": "workbench/s1/child/c.txt"}
    root = Path(project.project.path)
    assert (root / "ablage/briefe/2026/c.txt").read_text() == "c"
    assert not (project.root / "s1/child/c.txt").exists()


def test_a_project_file_is_moved_renamed_and_never_overwritten(project):
    root = Path(project.project.path)
    (root / "inbox/alt.pdf").write_text("neu", encoding="utf-8")
    result = move(project, source="inbox/alt.pdf", target_folder="ablage/rechnungen")
    assert result.data["path"] == "ablage/rechnungen/alt (2).pdf"
    assert (root / "ablage/rechnungen/alt.pdf").read_text() == "alt"  # untouched
    renamed = move(project, source="inbox/scan.pdf", target_folder="ablage/rechnungen", new_name="2026-10-26 Strom")
    assert renamed.data["path"] == "ablage/rechnungen/2026-10-26 Strom.pdf"


def test_skip_and_error_on_a_taken_name(project):
    root = Path(project.project.path)
    (root / "inbox/alt.pdf").write_text("neu", encoding="utf-8")
    skipped = move(project, source="inbox/alt.pdf", target_folder="ablage/rechnungen", on_conflict="skip")
    assert skipped.data["action"] == "skipped" and (root / "inbox/alt.pdf").exists()
    assert move(project, source="inbox/alt.pdf", target_folder="ablage/rechnungen", on_conflict="error").is_error


def test_copy_leaves_the_source(project):
    result = move(project, source="knowledge/docs/b.txt", target_folder="ablage", keep_source=True)
    assert result.data["action"] == "copied"
    assert (Path(project.project.path) / "knowledge/docs/b.txt").exists()


def test_shared_inputs_are_only_copied(project):
    """A file of a parent session or the workbench root is a flow's shared
    input: never changed, so not moved either."""
    assert move(project, source="root.txt", target_folder="ablage").is_error
    assert move(project, source="root.txt", target_folder="ablage", keep_source=True).data["action"] == "copied"
    assert (project.root / "root.txt").exists()


@pytest.mark.parametrize("target", ["agents", "flows/x", "scripts", ".forge/workbench/s2", ".git", "..", "/tmp", "."])
def test_definition_and_hidden_folders_are_closed_as_targets(project, target):
    assert move(project, source="c.txt", target_folder=target).is_error
    assert (project.root / "s1/child/c.txt").exists()


@pytest.mark.parametrize("source", ["agents/a.md", ".env", ".forge/workbench/s2/secret.txt", "../outside/secret.txt"])
def test_definition_and_hidden_files_are_closed_as_sources(project, source):
    assert move(project, source=source, target_folder="ablage").is_error


def test_escapes_of_the_session_stay_closed(project):
    # The fixture's project is tmp_path: its "outside" folder is a project folder here
    for path in [e for e in project.escapes() if Path(e).is_absolute() is False or "outside" not in e]:
        assert move(project, source=path, target_folder="ablage", keep_source=True).is_error, path


def test_a_link_into_agents_does_not_open_it(project):
    root = Path(project.project.path)
    if not symlink(root / "ablage" / "link", root / "agents"):
        pytest.skip("no symbolic links on this system")
    assert move(project, source="c.txt", target_folder="ablage/link").is_error
    assert move(project, source="ablage/link/a.md", target_folder="ablage").is_error


def test_list_files_shows_the_projects_own_folders_only(project):
    top = run_tool(list_files, project.project, json_output=True).data
    assert {"ablage", "inbox", "knowledge"} <= set(top["folders"])
    assert not {"agents", ".forge", ".env"} & set(top["folders"] + [f["name"] for f in top["files"]])
    deep = run_tool(list_files, project.project, json_output=True, folder="ablage", recursive=True, pattern="*.PDF").data
    assert deep["folders"] == ["ablage/rechnungen"] and [f["path"] for f in deep["files"]] == ["ablage/rechnungen/alt.pdf"]
    assert run_tool(list_files, project.project, folder="agents").is_error
    assert run_tool(list_files, project.project, folder="fehlt").is_error
    text = str(run_tool(list_files, project.project, folder="inbox"))
    assert "inbox/scan.pdf" in text


def test_a_missing_folder_names_the_folders_there(project):
    """B's trial: list_files on 'knowledge/berufung', a folder the project
    has under another name; the correction then rebuilt the flow. The
    message names the folders, so the example is fixed instead."""
    knowledge = Path(project.project.path) / "knowledge"
    (knowledge / "quellen").mkdir(parents=True, exist_ok=True)
    missing = run_tool(list_files, project.project, json_output=True, folder="knowledge/berufung")
    assert "Folder 'knowledge/berufung' not found in the project. Folders in 'knowledge': " in missing
    assert "quellen" in str(missing)


def test_a_refused_folder_says_how_folders_are_written(project):
    """'.forge/inbox/docs' for list_files: the old message ('not open for
    filing') did not say what to write instead."""
    error = str(run_tool(list_files, project.project, folder=".forge/inbox/docs"))
    assert "relative to the project folder, e.g. 'ablage'" in error and "folder trigger" in error
    assert "folder trigger" not in str(run_tool(list_files, project.project, folder="agents"))


def test_an_empty_target_folder_is_the_work_folder(project):
    """An agent that wanted to rename a file of its work folder wrote
    'workbench/default_session' and got a project folder of that name."""
    renamed = move(project, source="c.txt", target_folder="", new_name="c.svg")
    assert renamed.data == {"path": "workbench/s1/child/c.svg", "action": "moved",
                            "source": "workbench/s1/child/c.txt"}
    assert (project.root / "s1/child/c.svg").read_text() == "c"
    # A project file is copied into it, not moved out of sight
    assert move(project, source="inbox/scan.pdf", target_folder="").is_error
    copied = move(project, source="inbox/scan.pdf", target_folder="", keep_source=True)
    assert copied.data["path"] == "workbench/s1/child/scan.pdf"
    assert (Path(project.project.path) / "inbox/scan.pdf").exists()


@pytest.mark.parametrize("target", ["workbench", "workbench/default_session", "Workbench/s1"])
def test_workbench_is_no_project_folder(project, target):
    refused = move(project, source="c.txt", target_folder=target)
    assert refused.is_error and "leave target_folder empty" in str(refused)
    assert (project.root / "s1/child/c.txt").exists() and not (project.root / "default_session").exists()
