"""
Visual Agent Forge - Knowledge Base Tool: Delete
================================================
Deletes files of knowledge/ with their index entries and source URL: what
the bin of Knowledge › Files does, for a flow after a person ticked the
files in a review (Bibliography: duplicates and documents not identified).

No agent has it by default: in a chat, "delete the duplicates" is easily
taken too wide. It asks first; a flow step whose review is the approval
runs it with approve: true.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import Field

from visual_agent_forge.backend.forge.tools.library.knowledge_move import inside_knowledge
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.knowledge.knowledge_status import delete_file
from visual_agent_forge.schemas.tools import ToolCategory


@ollama_tool(
    category=ToolCategory.KNOWLEDGE,
    name="knowledge_delete",
    description=(
        "Deletes files of the knowledge base with their index entries and source URLs, as the bin in "
        "Knowledge › Files does. A file that cannot be deleted is named under failed; the others are "
        "deleted. An empty list deletes nothing (a review where nothing was ticked). Not while an index "
        "update runs."
    ),
    requires_approval=True,
    data_note="{deleted: [path], failed: [{path, error}]}",
)
def knowledge_delete(
    _project: ProjectContext,
    paths: Annotated[list[str], Field(
        description="Files to delete, as knowledge_list_files gives them, e.g. ['ontology/a_2406.08223v2.pdf']",
    )],
    _json_output: bool = False,
) -> str | dict[str, Any]:
    deleted: list[str] = []
    failed: list[dict[str, str]] = []
    for path in dict.fromkeys(inside_knowledge(p) for p in paths or []):
        try:
            delete_file(_project, path)
            deleted.append(path)
        except Exception as exc:  # one file refused does not stop the others
            failed.append({"path": path, "error": str(exc) or type(exc).__name__})
    if _json_output:
        return {"deleted": deleted, "failed": failed}
    if not deleted and failed and all("indexing run" in f["error"] for f in failed):
        raise RuntimeError(failed[0]["error"])
    lines = [f"Deleted {len(deleted)} of {len(deleted) + len(failed)} files from the knowledge base."]
    if failed:
        lines.append("Not deleted:")
        lines += [f"- {f['path']}: {f['error']}" for f in failed]
    return "\n".join(lines)
