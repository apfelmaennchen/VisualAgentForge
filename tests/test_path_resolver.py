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
