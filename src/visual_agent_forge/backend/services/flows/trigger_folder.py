"""
Visual Agent Forge - Folder Trigger Files
=========================================
What a folder trigger sees: the files of a folder in the project's inbox
(.forge/inbox), when one is ready (fully written), and how it gets into the
run.

Polled, not watched: the same on Linux, macOS and Windows, on network
drives too, and files that arrived while VAF was not running are found on
the next look. A file is ready when its size and time did not change
between two looks and it is SETTLE_SECONDS old, so a scan still being
written or a download still coming in is left alone.

The run gets the file in its work folder (a copy, or the file itself with
`move: true`): tools reach only the session's files, and the run keeps what
it worked on.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import fnmatch
import shutil
from dataclasses import dataclass
from pathlib import Path

from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.schemas.flows import INBOX, FlowTrigger

SETTLE_SECONDS = 5
# Files still being written by browsers, office programs and copy tools
PARTIAL_SUFFIXES = (".part", ".partial", ".crdownload", ".download", ".tmp", ".opdownload")


@dataclass(frozen=True)
class FolderFile:
    name: str
    path: Path
    size: int
    mtime_ns: int

    @property
    def key(self) -> str:
        """Name, size and time: a file replaced by a new one is new."""
        return f"{self.name}|{self.size}|{self.mtime_ns}"


def folder_dir(project: ProjectContext, trigger: FlowTrigger) -> Path:
    """The watched folder in the project's inbox; PermissionError if it
    resolves outside it (a symbolic link pointing elsewhere)."""
    root = Path(project.path).resolve()
    inbox = (root / INBOX).resolve()
    folder = (inbox / (trigger.folder or "")).resolve()
    if folder == inbox or not folder.is_relative_to(inbox):
        raise PermissionError(f"Folder '{trigger.folder}' lies outside the project's inbox ({INBOX}).")
    return folder


def _wanted(name: str, patterns: list[str]) -> bool:
    if name.startswith((".", "~$")) or name.lower().endswith(PARTIAL_SUFFIXES):
        return False  # hidden files, office lock files, unfinished downloads
    return not patterns or any(fnmatch.fnmatch(name.lower(), p.lower()) for p in patterns)


def list_files(folder: Path, patterns: list[str]) -> list[FolderFile]:
    """The folder's files (not its sub-folders), oldest first; [] if the
    folder does not exist."""
    if not folder.is_dir():
        return []
    files = []
    for path in folder.iterdir():
        if not _wanted(path.name, patterns):
            continue
        try:
            if not path.is_file():
                continue
            stat = path.stat()
        except OSError:
            continue  # removed meanwhile
        files.append(FolderFile(path.name, path, stat.st_size, stat.st_mtime_ns))
    return sorted(files, key=lambda f: (f.mtime_ns, f.name))


def ready(files: list[FolderFile], previous: dict[str, tuple[int, int]], now: float,
          settle: float | None = None) -> list[FolderFile]:
    """The files unchanged since the last look and at least `settle`
    seconds (SETTLE_SECONDS) old."""
    settle = SETTLE_SECONDS if settle is None else settle
    return [
        f for f in files
        if previous.get(f.name) == (f.size, f.mtime_ns) and now - f.mtime_ns / 1e9 >= settle
    ]


def settled(files: list[FolderFile], now: float, settle: float | None = None) -> list[FolderFile]:
    """For a test fire: files old enough, without a second look."""
    settle = SETTLE_SECONDS if settle is None else settle
    return [f for f in files if now - f.mtime_ns / 1e9 >= settle]


def place(file: FolderFile, destination: Path, move: bool) -> Path:
    """Copies or moves the file into the run's work folder; a name taken
    there gets a number ('scan (2).pdf')."""
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / file.name
    number = 2
    while target.exists():
        target = destination / f"{file.path.stem} ({number}){file.path.suffix}"
        number += 1
    if move:
        shutil.move(str(file.path), str(target))
    else:
        shutil.copy2(file.path, target)
    return target


def undo(file: FolderFile, placed: Path, moved: bool) -> None:
    """The run did not start: a moved file goes back, a copy is removed."""
    if moved:
        if not file.path.exists():
            shutil.move(str(placed), str(file.path))
    else:
        placed.unlink(missing_ok=True)
