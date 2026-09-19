from pydantic import BaseModel, Field
from typing import List, Dict, Any, Literal


class ToolInfo(BaseModel):
    name: str = Field(..., description="The unique name of the tool")
    summary: str = Field(..., description="A brief summary of what the tool does")


class ToolInfoListResponse(BaseModel):
    tools: List[ToolInfo]


class FunctionParameters(BaseModel):
    type: Literal["object"] = "object"
    properties: Dict[str, Dict[str, Any]] = Field(
        default_factory=dict,
        description="Dictionary mapping parameter names to JSON schema field definitions."
    )
    required: List[str] = Field(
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