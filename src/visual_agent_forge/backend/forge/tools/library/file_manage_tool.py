"""
Visual Agent Forge - Filing: move_file and list_files
=====================================================
Files a document into a folder of the project, e.g. a scan a folder
trigger brought into the run's work folder goes to `ablage/rechnungen/`,
and shows what a folder holds, so a model or a flow can pick a folder
that exists.

Reach and rules are in path_resolver (filing): the project's own folders
and the session's files, never the folders that define what runs or
anything hidden. Nothing is overwritten or deleted: a name taken in the
target folder gets a number, or the file is skipped.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import fnmatch
import shutil
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

from pydantic import Field

from visual_agent_forge.backend.forge.tools.path_resolver import (
    filing_display,
    filing_relative,
    project_folder,
    resolve_filing_source,
    safe_filename,
    session_dir,
)
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.schemas.tools import ToolCategory

MAX_ENTRIES = 200


def _free_name(folder: Path, name: str) -> Path:
    """folder/name, or 'name (2).ext', 'name (3).ext' … like the folder
    trigger names a file that is already there."""
    target = folder / name
    stem, suffix = Path(name).stem, Path(name).suffix
    number = 2
    while target.exists():
        target = folder / f"{stem} ({number}){suffix}"
        number += 1
    return target


@ollama_tool(
    category=ToolCategory.DOCUMENTS,
    name="move_file",
    description=(
        "Moves (or copies) a file into a folder of the project, e.g. 'ablage/rechnungen/2026'; "
        "missing folders are created. The file can come from the work folder or a project folder "
        "('inbox/scan.pdf'). Never overwrites: a name taken gets a number ('scan (2).pdf'), or with "
        "on_conflict 'skip' the file stays. Not into or out of agents, tasks, skills, flows, scripts "
        "or hidden folders. An empty target_folder is your work folder: to rename a file there "
        "(new_name), or to copy a project file into it (keep_source=true)."
    ),
    data_note="{path (relative to the project), action: moved|copied|skipped, source}",
)
def move_file(
    _project: ProjectContext,
    _session_id: str,
    source: Annotated[str, Field(description="The file: a name in the work folder, or a path in the project, e.g. 'inbox/scan.pdf'")],
    target_folder: Annotated[str, Field(description="Folder relative to the project folder, e.g. 'ablage/rechnungen' "
                                                    "(created if missing); '' for your work folder")],
    new_name: Annotated[
        str | None, Field(description="Optional new file name; without an extension the old one is kept")
    ] = None,
    keep_source: Annotated[bool, Field(description="Copy instead of move: the source stays")] = False,
    on_conflict: Annotated[
        str, Field(description="When the name is taken: 'rename' (default, adds a number), 'skip' or 'error'")
    ] = "rename",
    _json_output: bool = False,
) -> str | dict[str, Any]:
    if on_conflict not in ("rename", "skip", "error"):
        raise ValueError("on_conflict must be 'rename', 'skip' or 'error'.")
    path, movable = resolve_filing_source(_project, _session_id, source)
    if not keep_source and not movable:
        raise PermissionError(
            f"'{path.name}' is a shared input of the flow (it is never changed): copy it with keep_source=true.")
    raw = str(target_folder or "").strip().replace("\\", "/").strip("/")
    if not raw:
        # The work folder: a rename there, or a copy of a project file to
        # work on. A project file is not moved out of sight into it.
        folder = session_dir(_project, _session_id, create=True)
        in_workbench = path.is_relative_to(Path(_project.workbench_dir).resolve())
        if not keep_source and not in_workbench:
            raise PermissionError(f"'{path.name}' is a project file: copy it into your work folder with "
                                  "keep_source=true, or give a project folder.")
    else:
        # The work folder lies in .forge, not here: 'workbench/<session>'
        # made a project folder of that name that only looked like it
        if raw.split("/")[0].casefold().rstrip(". ") == "workbench":
            raise PermissionError("The work folder is no project folder: leave target_folder empty to stay "
                                  "in your work folder (e.g. to rename a file with new_name).")
        folder = project_folder(_project, target_folder, create=True)
        if filing_relative(_project, folder) == Path("."):
            raise PermissionError("Give a folder of the project, not the project itself ('' is your work folder).")

    name = safe_filename(new_name, fallback="") if new_name else path.name
    if not name:
        raise ValueError(f"Invalid file name '{new_name}'.")
    if not Path(name).suffix:
        name += path.suffix
    target = folder / name
    action = "copied" if keep_source else "moved"
    if target.resolve() == path:
        action = "skipped"  # already there
    elif target.exists():
        if on_conflict == "error":
            raise FileExistsError(f"'{filing_display(_project, target)}' already exists.")
        if on_conflict == "skip":
            action = "skipped"
        else:
            target = _free_name(folder, name)
    if action == "copied":
        shutil.copy2(path, target)
    elif action == "moved":
        shutil.move(str(path), str(target))

    shown = filing_display(_project, target)
    if _json_output:
        return {"path": shown, "action": action, "source": filing_display(_project, path)}
    if action == "skipped":
        return f"Skipped: '{shown}' already exists; '{path.name}' stays where it was."
    return f"{action.capitalize()} '{path.name}' to {shown}."


@ollama_tool(
    category=ToolCategory.DOCUMENTS,
    name="list_files",
    description=(
        "Lists the folders and files in a folder of the project. folder '.' is the project folder "
        "itself, 'ablage' a folder in it; VAF's own folders (agents, flows, .forge …) are left out. "
        "Optional: only some files (pattern '*.pdf'), also those in sub-folders (recursive). "
        "E.g. to see which filing folders exist before moving a file."
    ),
    data_note="{folder, folders: [path], files: [{path, name, size, modified}], truncated}",
    read_only=True,
)
def list_files(
    _project: ProjectContext,
    folder: Annotated[str, Field(description="Folder relative to the project folder, e.g. 'ablage' or "
                                             "'ablage/2026'; '.' for the project folder itself")] = ".",
    pattern: Annotated[str, Field(description="Only files matching this, e.g. '*.pdf'")] = "*",
    recursive: Annotated[bool, Field(description="Also the files of sub-folders")] = False,
    _json_output: bool = False,
) -> str | dict[str, Any]:
    base = project_folder(_project, folder)
    entries = sorted(base.rglob("*") if recursive else base.iterdir(), key=lambda p: p.as_posix().lower())
    folders: list[str] = []
    files: list[dict[str, Any]] = []
    truncated = False
    for entry in entries:
        if filing_relative(_project, entry) is None:
            continue  # agents/, .forge, .env … and what lies below them
        if len(folders) + len(files) >= MAX_ENTRIES:
            truncated = True
            break
        shown = filing_display(_project, entry)
        if entry.is_dir():
            folders.append(shown)
        elif entry.is_file() and fnmatch.fnmatch(entry.name.lower(), (pattern or "*").lower()):
            stat = entry.stat()
            files.append({"path": shown, "name": entry.name, "size": stat.st_size,
                          "modified": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds")})
    name = filing_display(_project, base) if base != Path(_project.path).resolve() else "."
    if _json_output:
        return {"folder": name, "folders": folders, "files": files, "truncated": truncated}
    if not folders and not files:
        return f"Folder '{name}' is empty" + (f" (no files matching '{pattern}')." if pattern not in ("", "*") else ".")
    lines = [f"Folder '{name}' ({len(folders)} folder{'s' * (len(folders) != 1)}, "
             f"{len(files)} file{'s' * (len(files) != 1)}):"]
    lines += [f"- {f}/" for f in folders]
    lines += [f"- {f['path']} ({f['size']} bytes, {f['modified']})" for f in files]
    if truncated:
        lines.append(f"(only the first {MAX_ENTRIES} entries; give a sub-folder or a pattern)")
    return "\n".join(lines)
