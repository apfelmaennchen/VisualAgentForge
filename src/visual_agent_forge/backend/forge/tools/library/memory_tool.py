"""
Visual Agent Forge - Memory Tools
=================================
Let agents remember facts within a session (key/value). A fact is shared
by all agents of the session, or private to the storing agent. Sub-agents
use their caller's session (like for files, see path_resolver), so a fact
the caller shared is theirs to read and vice versa.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any, TypeVar

from pydantic import Field

from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.forge.tools.path_resolver import file_session_id
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.schemas.tools import ToolCategory
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services import memory_service
from visual_agent_forge.backend.services.memory_service import SHARED

MAX_KEY_CHARS = 200
MAX_VALUE_CHARS = 20_000

T = TypeVar("T")


def _with_memory(project: ProjectContext, action: Callable[[Any], T]) -> T:
    """Runs `action` with its own DB session (closed afterwards)."""
    db = get_session_by_path(project.db_path)
    try:
        return action(db)
    finally:
        db.close()


def _clean_key(key: str) -> str:
    value = str(key or "").strip()
    if not value:
        raise ValueError("The key must not be empty.")
    if len(value) > MAX_KEY_CHARS:
        raise ValueError(f"The key is longer than {MAX_KEY_CHARS} characters.")
    return value


@ollama_tool(
    category=ToolCategory.AGENT,
    name="memory_store_fact",
    description=(
        "Stores a fact or preference for this session under a short key (overwrites the "
        "old value). Shared facts are visible to all agents of the session, private ones "
        "only to you."
    ),
)
def memory_store_fact(
    _project: ProjectContext,
    key: Annotated[str, Field(description="Short descriptive key, e.g. 'customer_name'")],
    value: Annotated[str, Field(description="The information to remember")],
    is_private: Annotated[
        bool, Field(default=False, description="True: only you can read it; default shared")
    ] = False,
    _session_id: str = "default_session",
    _agent_id: str = SHARED,
) -> str:
    clean_key = _clean_key(key)
    text = str(value)
    if len(text) > MAX_VALUE_CHARS:
        raise ValueError(f"The value is longer than {MAX_VALUE_CHARS:,} characters; store a summary instead.")
    owner = _agent_id if is_private and _agent_id else SHARED
    session = file_session_id(_session_id)
    _with_memory(_project, lambda db: memory_service.store_fact(db, session, clean_key, text, agent_id=owner))
    return f"Stored '{clean_key}' ({'private' if owner != SHARED else 'shared'})."


@ollama_tool(
    category=ToolCategory.AGENT,
    name="memory_retrieve_fact",
    description=(
        "Reads a stored fact by its key (your private value first, then the shared one). "
        "Use memory_list_keys if you do not know the key."
    ),
)
def memory_retrieve_fact(
    _project: ProjectContext,
    key: Annotated[str, Field(description="Key of the fact")],
    _session_id: str = "default_session",
    _agent_id: str = SHARED,
) -> str:
    clean_key = _clean_key(key)
    session = file_session_id(_session_id)
    value = _with_memory(_project, lambda db: memory_service.retrieve_fact(db, session, clean_key, agent_id=_agent_id))
    if value is None:
        return f"Nothing stored under '{clean_key}'. Use memory_list_keys to see the stored keys."
    return value


@ollama_tool(
    category=ToolCategory.AGENT,
    name="memory_list_keys",
    description="Lists the keys of all facts you can read in this session (shared and your private ones).",
)
def memory_list_keys(
    _project: ProjectContext,
    _session_id: str = "default_session",
    _agent_id: str = SHARED,
) -> str:
    session = file_session_id(_session_id)
    keys = _with_memory(_project, lambda db: memory_service.list_keys(db, session, agent_id=_agent_id))
    if not keys:
        return "No facts stored in this session yet."
    return "Stored keys: " + ", ".join(f"{k} (private)" if private else k for k, private in keys)
