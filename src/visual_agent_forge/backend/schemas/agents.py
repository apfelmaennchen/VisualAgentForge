from typing import Any, List, Optional
from pydantic import BaseModel, Field, ConfigDict, field_validator
from visual_agent_forge.config import settings
from visual_agent_forge.schemas.models import resolve_model

class OllamaOptionsSchema(BaseModel):
    """
    Flexible Ollama options configuration.
    Validates common options while allowing any future/custom Ollama parameters seamlessly.
    """
    # Common defaults (can be overridden via AGENT.md)
    num_ctx: Optional[int] = 16384
    num_thread: Optional[int] = 1
    # think: Optional[str] = "medium"
    # num_gpu: Optional[int] = 99
    # temperature: Optional[float] = 0.6
    # top_p: Optional[float] = 0.9
    # top_k: Optional[int] = 40
    # min_p: Optional[float] = 0.05
    # seed: Optional[int] = None
    # repeat_penalty: Optional[float] = 1.1
    # repeat_last_n: Optional[int] = 64
    # presence_penalty: Optional[float] = None
    # frequency_penalty: Optional[float] = None
    # num_predict: Optional[int] = None
    # stop: Optional[List[str]] = None
    # kv_cache_type: Optional[str] = "q4_0"

    # Allows any unknown parameters (e.g., think, kv_cache_type, top_p) to pass through
    model_config = ConfigDict(extra="allow")

class AgentConfig(BaseModel):
    """Full representation of an Agent."""
    name: str
    model: str = Field(default="default", validate_default=True)  # alias, see resolve_model
    max_tool_turns: int = 1
    tools: List[str] = Field(default_factory=list)
    skills: List[str] = Field(default_factory=list)  # skills/ this agent may load ('*' = all)
    approval_required: List[str] = Field(
        default_factory=list,
        description="Tools whose calls always wait for a person's approval ('*' = every tool)",
    )
    auto_approve: List[str] = Field(
        default_factory=list,
        description="Tools that normally need approval but run without asking for this agent",
    )
    options: OllamaOptionsSchema = Field(default_factory=OllamaOptionsSchema)
    system_prompt: str
    include_thinking_history: bool = False
    preload_skills: bool = Field(
        default=False,
        description="Put the instructions of the listed skills into the system prompt instead of "
        "letting the agent load them (not with skills: ['*'])",
    )

    @field_validator("model", mode="before")
    @classmethod
    def _resolve_model_alias(cls, value: Any) -> str:
        """'default' / 'default-vision' -> the configured models."""
        return resolve_model(value, settings.DEFAULT_MODEL, settings.DEFAULT_VISION_MODEL)

class AgentInfo(BaseModel):
    """Summary representation of an Agent file inside a project."""

    name: str
    agent_id: str = Field(
        ...,
        description="Identifier relative to agents_dir (e.g., 'research/finance_agent').",
    )
    file_name: str
    file_path: str
    config: AgentConfig

class AgentNameResponse(BaseModel):
    agents: List[str]
    count: int