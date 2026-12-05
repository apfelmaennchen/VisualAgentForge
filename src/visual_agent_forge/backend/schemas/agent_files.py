"""
An agent file (agents/*.md) as the backend reads it: defaults and the model
alias come from the app settings. API clients get schemas.agents.AgentInfo.
"""

from typing import Any, List, Literal, Optional
from pydantic import BaseModel, Field, ConfigDict, field_validator
from visual_agent_forge.config import settings
from visual_agent_forge.schemas.sessions import SESSION_NAME
from visual_agent_forge.schemas.models import resolve_model

class OllamaOptionsSchema(BaseModel):
    """
    Flexible Ollama options configuration.
    Validates common options while allowing any future/custom Ollama parameters seamlessly.
    No defaults: what an agent runs with stands in its file (an option it
    leaves out is Ollama's own default), nothing is added here unseen.
    `num_ctx: default` is VAF_DEFAULT_CONTEXT, as `model: default` is
    VAF_DEFAULT_MODEL: one size for all agents, since Ollama reloads a
    model whose num_ctx changes.
    """
    num_ctx: Optional[int] = None

    @field_validator("num_ctx", mode="before")
    @classmethod
    def _resolve_context_alias(cls, value: Any) -> Any:
        return settings.DEFAULT_CONTEXT if isinstance(value, str) and value.strip() == "default" else value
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
    # Rounds of tool calls per turn; an agent file without it gets the default
    # (it used to be 1, which with the old counting allowed no tool at all)
    max_tool_turns: int = Field(default_factory=lambda: settings.DEFAULT_MAX_TOOL_TURNS, ge=0)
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
    include_thinking_history: bool | Literal["auto"] = Field(
        default="auto",
        description="Whether earlier turns' thinking goes back to the model; auto: by the model's family "
        "(left out for gemma4 as its guidelines say, kept for the others, which keeps Ollama's cache)",
    )
    preload_skills: bool = Field(
        default=False,
        description="Put the instructions of the listed skills into the system prompt instead of "
        "letting the agent load them (not with skills: ['*'])",
    )
    session: Optional[str] = Field(
        default=None,
        description="The agent's own conversation: picking the agent in the Workbench opens this "
        "session (created on first use), e.g. 'trico'. Letters, digits, '-', '_' and '.'",
    )

    @field_validator("model", mode="before")
    @classmethod
    def _resolve_model_alias(cls, value: Any) -> str:
        """'default' / 'default-vision' / 'default-builder' -> the configured models."""
        return resolve_model(value, settings.DEFAULT_MODEL, settings.DEFAULT_VISION_MODEL, settings.BUILDER_MODEL)

    @field_validator("session", mode="before")
    @classmethod
    def _plain_session_name(cls, value: Any) -> str | None:
        """A plain name: a session id is also a folder name in the workbench."""
        if value is None or not str(value).strip():
            return None
        name = str(value).strip()
        if not SESSION_NAME.fullmatch(name):
            raise ValueError(f"session '{name}' must be a plain name (letters, digits, '-', '_', '.').")
        return name
