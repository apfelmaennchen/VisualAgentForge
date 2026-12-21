from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, computed_field


class PhaseType(str, Enum):
    AGENT_REASONING = "agent_reasoning"
    TOOL_SELECTION = "tool_selection"
    TOOL_EXECUTION = "tool_execution"
    FINAL_SYNTHESIS = "final_synthesis"


class PhaseTelemetry(BaseModel):
    phase_type: PhaseType
    name: str

    # E2E Wall-Clock Latenzen
    wall_duration: float = 0.0
    ttft_wall: float = 0.0

    # Native Ollama Telemetrie (in Sekunden umgerechnet)
    gpu_load_sec: float = 0.0
    gpu_prefill_sec: float = 0.0
    gpu_eval_sec: float = 0.0
    ollama_total_sec: float = 0.0

    prompt_tokens: int = 0
    eval_tokens: int = 0
    done_reason: str = "stop"

    @classmethod
    def from_ollama_chunk(
        cls,
        phase_type: PhaseType,
        name: str,
        chunk_dict: dict[str, Any],
        wall_duration: float,
        ttft_wall: float,
    ) -> PhaseTelemetry:
        """Builds the phase metrics from the final Ollama chunk.

        Fields may be missing *or* None (e.g. cloud models report no local
        load/eval durations); both count as 0 instead of failing the turn.
        """

        def number(key: str) -> float:
            value = chunk_dict.get(key)
            return value if isinstance(value, (int, float)) else 0

        return cls(
            phase_type=phase_type,
            name=name,
            wall_duration=wall_duration,
            ttft_wall=ttft_wall,
            gpu_load_sec=number("load_duration") / 1e9,
            gpu_prefill_sec=number("prompt_eval_duration") / 1e9,
            gpu_eval_sec=number("eval_duration") / 1e9,
            ollama_total_sec=number("total_duration") / 1e9,
            prompt_tokens=int(number("prompt_eval_count")),
            eval_tokens=int(number("eval_count")),
            done_reason=chunk_dict.get("done_reason") or "stop",
        )

    @computed_field
    @property
    def pure_inference_sec(self) -> float:
        return self.gpu_prefill_sec + self.gpu_eval_sec

    @computed_field
    @property
    def system_overhead_sec(self) -> float:
        raw_overhead = self.wall_duration - self.ollama_total_sec
        return max(0.0, raw_overhead)

    @computed_field
    @property
    def is_cold_load(self) -> bool:
        return self.gpu_load_sec > 0.5


class AgentTurnTelemetry(BaseModel):
    # Context & Tracing Metadata
    job_id: str | None = Field(
        default=None, description="Unique ID of the executing AgentJob"
    )
    agent_id: str | None = Field(
        default=None, description="ID of the executing agent"
    )
    task_id: str | None = Field(
        default=None, description="ID of the executed task template"
    )
    flow_id: str | None = Field(
        default=None, description="ID of the parent flow if executed within DAG"
    )
    flow_exec_id: str | None = Field(
        default=None, description="ID of the flow execution (run) this turn belongs to"
    )
    model: str | None = Field(
        default=None, description="Name of the LLM model used"
    )
    options: dict[str, Any] = Field(
        default_factory=dict,
        description="Ollama options the turn ran with (num_ctx, think, ...): an agent file edited "
        "later no longer tells which model and options an older turn used",
    )
    thinking_history: str | None = Field(
        default=None,
        description="Whether the thinking of earlier turns was sent and how that was decided, e.g. "
        "'left out (auto: gemma4 family)'",
    )
    system_prompt: str | None = Field(
        default=None,
        description="The system prompt the turn was sent, when the project keeps them "
        "(RECORD_SYSTEM_PROMPTS=true in its .env; off by default, it can be long)",
    )

    history: dict[str, Any] = Field(
        default_factory=dict,
        description="What of the session's earlier turns the model got: turns sent, those shortened "
        "to outlines (turn numbers), turns whose skills were left out, turns not sent at all; "
        "empty for a turn without history (a flow step, an isolated run)",
    )

    # Runtime Execution Details
    turn_index: int
    context_limit: int = 32768
    phases: list[PhaseTelemetry] = Field(default_factory=list)

    @computed_field
    @property
    def total_wall_time(self) -> float:
        return sum(p.wall_duration for p in self.phases)

    @computed_field
    @property
    def total_gpu_eval_time(self) -> float:
        return sum(p.gpu_eval_sec for p in self.phases)

    @computed_field
    @property
    def total_eval_tokens(self) -> int:
        return sum(p.eval_tokens for p in self.phases)

    @computed_field
    @property
    def current_context_tokens(self) -> int:
        """How full the context is in the newest model call (prompt and answer)."""
        if not self.phases:
            return 0
        for p in reversed(self.phases):
            if p.prompt_tokens > 0:
                return p.prompt_tokens + p.eval_tokens
        return 0


class StreamEvent(BaseModel):
    phase_type: PhaseType
    content_delta: str = ""
    thinking_delta: str = ""
    tool_call: dict[str, Any] | None = None
    phase_completed: PhaseTelemetry | None = None
    # Shown to the user as a notice step (e.g. the tool limit was reached)
    notice: str | None = None
    # Text of an answer Ollama stopped and the orchestrator dropped: taken
    # back from the answer shown so far (it was streamed before the error)
    retract: str = ""