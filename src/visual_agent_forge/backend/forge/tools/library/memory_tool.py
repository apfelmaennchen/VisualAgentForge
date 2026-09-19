# This is a prototype / proof of concept, not yet fully implemented
# key/value pairs are stored per session
from typing import Annotated, Any

from pydantic import Field

from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.memory_service import MemoryService


def _get_memory_service(project: ProjectContext) -> MemoryService:
    """Helper to instantiate MemoryService from the active project context."""
    db_path = project.db_path
    if not db_path:
        raise ValueError("No 'db_path' found in active project context.")

    db_session = get_session_by_path(db_path)
    return MemoryService(db_session=db_session)

@ollama_tool(
    name="memory_store_fact",
    description="Store an important fact or preference in memory.",
)
def memory_store_fact(
        _project: ProjectContext,
        key: Annotated[str, Field(description="A short descriptive key.")],
        value: Annotated[str, Field(description="The information to remember.")],
        is_private: Annotated[
            bool, Field(description="If true, only this agent can see the fact. Default false (shared).")] = False,
        _session_id: str = "default_session",
        _agent_id: str = "shared",
) -> str:
    try:
        service = _get_memory_service(_project)
        target_agent = _agent_id if is_private else "shared"

        service.store_fact(
            session_id=_session_id,
            key=key,
            value=value,
            agent_id=target_agent
        )
        scope_str = "private" if is_private else "shared"
        return f"Successfully stored '{key}' in {scope_str} memory."
    except Exception as e:
        return f"Failed to store memory: {e!s}"

@ollama_tool(
    name="memory_retrieve_fact",
    description=(
            "Retrieve a specific fact from your memory using its key. "
            "If you cannot remember a key, use the 'memory_list_keys' tool to see all stored keys."
    ),
)

# TODO Add agent_id to retrieve private and shared facts
def memory_retrieve_fact(
        _project: ProjectContext,
        key: Annotated[str, Field(description="The key of the memory to retrieve.")],
        _session_id: str = "default_session",
) -> str:
    try:
        service = _get_memory_service(_project)
        val = service.retrieve_fact(session_id=_session_id, key=key)
        if val is None:
            return f"No memory found for key '{key}'."
        return str(val)
    except Exception as e:
        return f"Failed to retrieve memory: {e!s}"


# TODO Make sure that without agent_id only shared keys are returned
@ollama_tool(
    name="memory_list_keys",
    description="List all available keys in your memory so you know what you have stored.",
)
def memory_list_keys(
        _project: ProjectContext,
        _session_id: str = "default_session",
) -> str:
    try:
        service = _get_memory_service(_project)
        keys = service.list_keys(session_id=_session_id)
        if not keys:
            return "Memory is currently empty."
        return f"Stored keys: {', '.join(keys)}"
    except Exception as e:
        return f"Failed to list memory keys: {e!s}"