"""
Visual Agent Forge - Knowledge Base Tool: Move
==============================================
Moves files of knowledge/ into another folder, each with its index entries
and source URL: what the move button of Knowledge › Files does, for an
agent sorting a folder by subject (Trico after Collect sources, so that
Synthesize documents can write one dossier per subject).

It changes the project, so a call needs a person's approval; the approval
shows every path and the target, which is the proposal the person checks.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import Field

from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.knowledge.knowledge_status import (
    create_folder,
    move_file,
    resolve_folder,
)
from visual_agent_forge.schemas.tools import ToolCategory


def inside_knowledge(path: str) -> str:
    """A path as knowledge_list_files gives it; 'knowledge/…' is taken too."""
    path = str(path or "").strip().strip("/")
    return path[len("knowledge/"):] if path.startswith("knowledge/") else path


@ollama_tool(
    category=ToolCategory.KNOWLEDGE,
    name="knowledge_move",
    description=(
        "Moves files of the knowledge base into another folder, e.g. to sort a large folder by subject. "
        "Each file keeps its index entries and source URL, nothing is indexed again; the folder is created "
        "if missing. A file whose name is taken in the target stays where it is and is named under failed; "
        "the others move. Not while an index update runs."
    ),
    requires_approval=True,
    data_note="{folder, moved: [{from, to}], failed: [{path, error}]}",
)
def knowledge_move(
    _project: ProjectContext,
    paths: Annotated[list[str], Field(
        description="Files to move, as knowledge_list_files gives them, e.g. ['ontology/owl-primer.pdf']",
        min_length=1,
    )],
    folder: Annotated[str, Field(
        description="Target folder in knowledge/, e.g. 'ontology/reasoning'; '' for the top level",
    )],
    _json_output: bool = False,
) -> str | dict[str, Any]:
    target = inside_knowledge(folder)
    if target and not resolve_folder(_project, None)[0].joinpath(target).is_dir():
        create_folder(_project, target)  # checks the name
    moved: list[dict[str, str]] = []
    failed: list[dict[str, str]] = []
    for path in dict.fromkeys(inside_knowledge(p) for p in paths):  # a path given twice moves once
        try:
            moved.append({"from": path, "to": move_file(_project, path, target)})
        except Exception as exc:  # one file refused does not stop the others
            failed.append({"path": path, "error": str(exc) or type(exc).__name__})
    if _json_output:
        return {"folder": target, "moved": moved, "failed": failed}
    where = f"knowledge/{target}" if target else "knowledge/"
    if not moved and failed and all("indexing run" in f["error"] for f in failed):
        raise RuntimeError(failed[0]["error"])  # nothing moved for one reason: say it once
    lines = [f"Moved {len(moved)} of {len(moved) + len(failed)} files to {where}; they stay indexed "
             "and keep their URLs."]
    if failed:
        lines.append("Not moved:")
        lines += [f"- {f['path']}: {f['error']}" for f in failed]
    return "\n".join(lines)
