from fastapi import APIRouter, HTTPException, Query, Depends

from visual_agent_forge.backend.core.project_loader import (
    get_current_project,
    CurrentProject,
)
from visual_agent_forge.backend.forge.tools import ALL_TOOLS_MAP, ALL_TOOLS
from visual_agent_forge.backend.schemas.tools import OllamaToolSchema, ToolInfo, ToolInfoListResponse

router = APIRouter()

@router.get(
    "",
    response_model=ToolInfoListResponse,
    summary="Get available tools",
    description="Returns a list of available tool names and summaries.",
)
def get_available_tools(
        project: CurrentProject,
):
    """Returns a list of available tool names and summaries."""
    result: dict[str, list[ToolInfo]] = {"tools": []}

    for fn in ALL_TOOLS:
        if hasattr(fn, "get_summary"):
            tool_sum = fn.get_summary(max_len=100)
        else:
            tool_sum = ""
        if hasattr(fn, "get_name"):
            tool_name = fn.get_name()
        else:
            tool_name = getattr(
                fn, "tool_name", getattr(fn, "__name__", str(fn))
            )
        tool_info = ToolInfo(name=tool_name, summary=tool_sum)
        result["tools"].append(tool_info)

    return result

@router.get(
    "/{tool_name}",
    response_model=OllamaToolSchema,
    summary="Returns the ollama tool schema of a specific tool.",
    description="Returns the ollama tool schema of a specific tool."
)
def get_tool_detail(
    tool_name: str,
    project: CurrentProject,
):
    """Returns the ollama tool schema of a specific tool."""
    fn = ALL_TOOLS_MAP.get(tool_name, "")
    schema = getattr(fn, "ollama_schema", getattr(fn, "schema", None))

    return schema

