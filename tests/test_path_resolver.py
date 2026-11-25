"""Path rules every file tool relies on (see path_resolver module docstring)."""

import pytest

from tool_helpers import workbench  # noqa: F401  (fixture)
from visual_agent_forge.backend.forge.tools.path_resolver import (
    MAX_FILE_SIZE_MB,
    resolve_read_path,
    resolve_write_path,
    safe_filename,
    session_dir,
    unique_path,
)


@pytest.mark.parametrize(
    "path, expected",
    [
        ("c.txt", "s1/child/c.txt"),          # own session
        ("a.txt", "s1/a.txt"),                # file directly in the parent session
        ("root.txt", "root.txt"),             # file directly in the workbench root
        ("s1/a.txt", "s1/a.txt"),             # relative to the workbench root
        ("some/dir/c.txt", "s1/child/c.txt"), # unknown folders: file name alone
    ],
)
def test_allowed_reads(workbench, path, expected):
    assert resolve_read_path(workbench.project, "s1/child", path) == (workbench.root / expected).resolve()


def test_absolute_path_inside_the_session_is_allowed(workbench):
    target = workbench.root / "s1" / "child" / "c.txt"
    assert resolve_read_path(workbench.project, "s1/child", str(target)) == target.resolve()


def test_escapes_are_blocked(workbench):
    for path in workbench.escapes():
        with pytest.raises(FileNotFoundError):
            resolve_read_path(workbench.project, "s1/child", path)


def test_parent_session_sees_its_subfolders_but_not_other_sessions(workbench):
    assert resolve_read_path(workbench.project, "s1", "sub/deep.txt").name == "deep.txt"
    with pytest.raises(FileNotFoundError):
        resolve_read_path(workbench.project, "s1", "../s2/secret.txt")


@pytest.mark.parametrize("session", ["", "..", "../x", "/tmp", "s1/../.."])
def test_invalid_session_ids(workbench, session):
    with pytest.raises(PermissionError):
        session_dir(workbench.project, session)


def test_size_limit(workbench):
    big = workbench.root / "s1" / "big.bin"
    with open(big, "wb") as f:
        f.truncate(MAX_FILE_SIZE_MB * 1024 * 1024 + 1)
    with pytest.raises(ValueError):
        resolve_read_path(workbench.project, "s1", "big.bin")


def test_write_new_files_go_to_the_session_folder(workbench):
    own = (workbench.root / "s1" / "child").resolve()
    for name in ("new.csv", "../../new.csv", "/etc/new.csv", "x/y/new.csv"):
        assert resolve_write_path(workbench.project, "s1/child", name) == own / "new.csv"


def test_write_existing_file_updates_in_place_and_symlinks_are_refused(workbench):
    assert resolve_write_path(workbench.project, "s1/child", "a.txt") == (workbench.root / "s1" / "a.txt").resolve()
    if workbench.has_link:
        with pytest.raises(PermissionError):
            resolve_write_path(workbench.project, "s1/child", "link.txt")
    with pytest.raises(PermissionError):
        resolve_write_path(workbench.project, "s1/child", "..")


def test_write_creates_missing_session_folder(workbench):
    target = resolve_write_path(workbench.project, "fresh/iteration_0", "out.txt")
    assert target.parent.is_dir() and target.parent.name == "iteration_0"


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("report (1).csv", "report (1).csv"),
        ("../../etc/passwd", "passwd"),
        ("C:\\temp\\x.pdf", "x.pdf"),
        ('a<b>:"c"?.txt', "a_b_c_.txt"),
        ("..", "file"),
        ("", "file"),
    ],
)
def test_safe_filename(raw, expected):
    assert safe_filename(raw) == expected


def test_unique_path(tmp_path):
    (tmp_path / "a.txt").write_text("x")
    (tmp_path / "a_1.txt").write_text("x")
    assert unique_path(tmp_path, "a.txt").name == "a_2.txt"
    assert unique_path(tmp_path, "b.txt").name == "b.txt"


# --- sub-agents work with their caller's files --------------------------------------

from visual_agent_forge.backend.forge.tools.path_resolver import (  # noqa: E402
    copy_on_write_path,
    file_session_id,
)

SUB = "sub_0123abcd"


@pytest.mark.parametrize(
    "session, expected",
    [
        (f"s1/{SUB}", "s1"),
        (f"s1/child/{SUB}/sub_89abcdef", "s1/child"),  # nested sub-agents
        (f"s1/loop_2/{SUB}", "s1/loop_2"),              # sub-agent inside a loop iteration
        ("s1/loop_2", "s1/loop_2"),                      # loop iterations stay isolated
        ("s1/sub_notahex", "s1/sub_notahex"),            # only real sub-agent ids
        (SUB, SUB),                                      # never the workbench root
    ],
)
def test_file_session_id(session, expected):
    assert file_session_id(session) == expected


def test_sub_agent_reads_the_callers_subfolders(workbench):
    """An image or spreadsheet in a sub-folder of the caller's session."""
    deep = workbench.root / "s1" / "sub" / "deep.txt"
    with pytest.raises(FileNotFoundError):  # a loop iteration of s1 must not
        resolve_read_path(workbench.project, "s1/child", "sub/deep.txt")
    assert resolve_read_path(workbench.project, f"s1/{SUB}", "sub/deep.txt") == deep.resolve()
    assert resolve_read_path(workbench.project, f"s1/child/{SUB}", "c.txt") == (workbench.root / "s1/child/c.txt").resolve()


def test_sub_agent_updates_shared_files_in_place_and_writes_next_to_the_caller(workbench):
    shared = (workbench.root / "s1" / "a.txt").resolve()
    assert copy_on_write_path(workbench.project, f"s1/{SUB}", shared) == shared
    assert resolve_write_path(workbench.project, f"s1/{SUB}", "a.txt") == shared
    assert resolve_write_path(workbench.project, f"s1/{SUB}", "chart.png") == (workbench.root / "s1" / "chart.png").resolve()
    assert not (workbench.root / "s1" / SUB).exists()  # no stray folder for files


def test_sub_agent_has_no_more_rights_than_its_caller(workbench):
    for path in workbench.escapes() + ["../s2/secret.txt", "s2/secret.txt"]:
        if path in ("../other/o.txt", "../sub/deep.txt"):
            continue  # inside the caller s1: allowed for s1 and its sub-agents
        with pytest.raises(FileNotFoundError):
            resolve_read_path(workbench.project, f"s1/{SUB}", path)
    with pytest.raises(PermissionError):
        session_dir(workbench.project, f"../{SUB}")


@pytest.mark.parametrize("folder", ["agents", "Agents", "FLOWS/sub", "scripts.", "tasks ", ".forge", "ablage/../agents"])
def test_filing_never_reaches_what_runs_in_any_spelling(workbench, folder):
    """macOS and Windows open 'Agents/' as agents/, Windows also 'scripts.'."""
    from pathlib import Path

    from visual_agent_forge.backend.forge.tools.path_resolver import filing_relative

    assert filing_relative(workbench.project, Path(workbench.project.path) / folder / "x.md") is None
    assert filing_relative(workbench.project, Path(workbench.project.path) / "ablage" / "x.md") is not None
