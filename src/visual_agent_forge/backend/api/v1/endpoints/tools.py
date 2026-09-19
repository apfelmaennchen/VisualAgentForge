from fastapi import APIRouter, HTTPException

from visual_agent_forge.backend.core.project_loader import CurrentProject
from visual_agent_forge.backend.forge.tools import get_all_tools, get_all_tools_map
from visual_agent_forge.backend.schemas.tools import (
    OllamaToolSchema,
    ToolInfo,
    ToolInfoListResponse,
)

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
    tools_list: list[ToolInfo] = []
    all_tools = get_all_tools()

    for fn in all_tools:
        # Resolve tool summary safely
        if hasattr(fn, "get_summary") and callable(fn.get_summary):
            tool_sum = fn.get_summary(max_len=100)
        else:
            tool_sum = getattr(fn, "summary", getattr(fn, "__doc__", "") or "")

        # Resolve tool canonical name
        if hasattr(fn, "get_name") and callable(fn.get_name):
            tool_name = fn.get_name()
        else:
            tool_name = getattr(
                fn, "tool_name", getattr(fn, "__name__", str(fn))
            )

        tools_list.append(ToolInfo(name=tool_name, summary=str(tool_sum or "")))

    return ToolInfoListResponse(tools=tools_list)


@router.get(
    "/{tool_name}",
    response_model=OllamaToolSchema,
    summary="Returns the ollama tool schema of a specific tool.",
    description="Returns the ollama tool schema of a specific tool.",
)
def get_tool_detail(
    tool_name: str,
    project: CurrentProject,
):
    """Returns the ollama tool schema of a specific tool."""
    all_tools_map = get_all_tools_map()

    # Normalize file extension suffixes (e.g. 'run_sub_agent.py' -> 'run_sub_agent')
    clean_name = tool_name.removesuffix(".py")
    fn = all_tools_map.get(tool_name) or all_tools_map.get(clean_name)

    if not fn:
        raise HTTPException(
            status_code=404,
            detail=f"Tool '{tool_name}' not found.",
        )

    # Extract schema safely (supports methods, properties, or dict attributes)
    schema = None
    if hasattr(fn, "get_schema") and callable(fn.get_schema):
        schema = fn.get_schema()
    elif hasattr(fn, "ollama_schema"):
        schema = getattr(fn, "ollama_schema")
        if callable(schema):
            schema = schema()
    elif hasattr(fn, "schema"):
        schema = getattr(fn, "schema")
        if callable(schema):
            schema = schema()

    if not schema:
        raise HTTPException(
            status_code=404,
            detail=f"Schema not defined for tool '{tool_name}'.",
        )

    return schema