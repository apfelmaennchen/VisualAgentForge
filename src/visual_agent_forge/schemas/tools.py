"""
Visual Agent Forge - Tool Schemas
=================================
Shared by the backend (tool decorator, /api/v1/tools, the generated tool
reference) and the frontend (the agent inspector's tool selector): the
categories tools belong to and what the UI shows about a tool.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class ToolCategory(str, Enum):
    """Every tool names one with @ollama_tool(category=...); the order here
    is the order in the reference and the UI."""

    MAIL = "mail"
    SPREADSHEETS = "spreadsheets"
    DOCUMENTS = "documents"
    KNOWLEDGE = "knowledge"
    WEB = "web"
    PLACES = "places"
    AGENT = "agent"

    @property
    def label(self) -> str:
        return CATEGORY_LABELS[self]


CATEGORY_LABELS: dict[ToolCategory, str] = {
    ToolCategory.MAIL: "Mail",
    ToolCategory.SPREADSHEETS: "Spreadsheets",
    ToolCategory.DOCUMENTS: "Documents and files",
    ToolCategory.KNOWLEDGE: "Knowledge",
    ToolCategory.WEB: "Web",
    ToolCategory.PLACES: "Places",
    ToolCategory.AGENT: "Agent helpers",
}


class ToolParameter(BaseModel):
    name: str
    type: str = Field(..., description="In words: text, integer, list of text, ...")
    required: bool = False
    default: object | None = None
    description: str = ""


class ToolInfo(BaseModel):
    name: str = Field(..., description="The unique name of the tool")
    summary: str = Field(..., description="The first line of the description")
    description: str = Field(default="", description="The full description the model sees")
    category: ToolCategory | None = None
    category_label: str = ""
    approval: str | None = Field(default=None, description="When a call waits for approval; None: never")
    settings: list[str] = Field(default_factory=list, description="Project settings (.env) the tool reads")
    in_flows: bool = Field(default=True, description="Whether a flow's tool step may call it")
    flow_note: str | None = Field(default=None, description="Why not, or a hint for flows")
    data_note: str | None = Field(default=None, description="What the tool's result holds in a flow (data)")
    read_only: bool = Field(default=False, description="Only reads: a watch trigger may call it")
    external_content: bool = Field(default=False, description="Brings outside content: the model reads it framed as data")
    parameters: list[ToolParameter] = Field(default_factory=list)
    prompt_tokens: int = Field(default=0, description="Estimated tokens its description fills in every call "
                               "of an agent that has it (from text length; the agent inspector measures)")


class ToolInfoListResponse(BaseModel):
    tools: list[ToolInfo]


# What the model gets for a tool (GET /api/v1/tools/{name})
class FunctionParameters(BaseModel):
    type: Literal["object"] = "object"
    properties: dict[str, dict[str, Any]] = Field(
        default_factory=dict,
        description="Dictionary mapping parameter names to JSON schema field definitions."
    )
    required: list[str] = Field(
        default_factory=list,
        description="List of required parameter names."
    )


class FunctionDefinition(BaseModel):
    name: str = Field(..., description="The name of the function/tool.")
    description: str = Field(..., description="A description of what the function does.")
    parameters: FunctionParameters = Field(
        ..., description="The JSON schema parameters object."
    )


class OllamaToolSchema(BaseModel):
    type: Literal["function"] = "function"
    function: FunctionDefinition
