from typing import Any, Dict, List, Optional, Union
from pydantic import BaseModel, ConfigDict, Field, field_validator


class UIMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    # Union allows both integer and string representations (e.g., from DB)
    id: Union[str, int]
    turn_id: Union[str, int]
    step_index: int
    role: str
    content: Optional[str] = ""
    steps: List[Dict[str, Any]] = Field(default_factory=list)
    status: str = Field(
        default="completed",
        description="running (steps saved while the job works), completed, cancelled, error or interrupted.",
    )

    # Optional execution metrics and telemetry data attached to the turn
    telemetry: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Execution metrics, token counts, and telemetry data for this turn.",
    )

    # Automatically converts numeric IDs to string values for JSON compatibility
    @field_validator("id", "turn_id", mode="before")
    @classmethod
    def convert_ids_to_string(cls, value: Any) -> str:
        if value is None:
            return ""
        return str(value)


class UISessionHistoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    session_id: str
    messages: List[UIMessageResponse] = Field(default_factory=list)