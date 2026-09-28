"""
Visual Agent Forge - Tool Schemas
=================================
Shared by the backend (tool decorator, /api/v1/tools, the generated tool
reference) and the frontend (the agent inspector's tool selector): the
categories tools belong to and what the UI shows about a tool.
"""

from __future__ import annotations

from enum import Enum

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
    parameters: list[ToolParameter] = Field(default_factory=list)


class ToolInfoListResponse(BaseModel):
    tools: list[ToolInfo]
