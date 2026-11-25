from fastapi import APIRouter, HTTPException

from visual_agent_forge.backend.core.project_loader import CurrentProject
from visual_agent_forge.backend.forge.tools import get_all_tools_map
from visual_agent_forge.backend.forge.tools.reference import all_tool_infos
from visual_agent_forge.schemas.tools import OllamaToolSchema
from visual_agent_forge.schemas.tools import ToolInfoListResponse

router = APIRouter()


@router.get(
    "",
    response_model=ToolInfoListResponse,
    summary="Get available tools",
    description="All tools grouped by category, with description, parameters, approval rule and settings.",
)
def get_available_tools(project: CurrentProject) -> ToolInfoListResponse:
    return ToolInfoListResponse(tools=all_tool_infos())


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
    fn = get_all_tools_map().get(tool_name.removesuffix(".py"))
    if fn is None:
        raise HTTPException(status_code=404, detail=f"Tool '{tool_name}' not found.")
    # Every tool gets its schema from @ollama_tool
    # The decorator hangs the schema on the function, which mypy cannot see
    return fn.ollama_schema  # type: ignore[attr-defined]
