"""
Visual Agent Forge - Tool call log
==================================
One row per tool call an agent made, written right after the call: what ran
with which arguments, the approval decision and the (shortened) result.
Append-only: nothing in VAF updates or deletes these rows (the dashboard
cleanup and clearing a session leave them alone), so the log still shows
what an agent did when its turn was cancelled or the chat history is gone.
"""

from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, Float, Integer, String, Text

from visual_agent_forge.backend.models import Base


class ToolCallLog(Base):
    __tablename__ = "tool_calls"

    id = Column(Integer, primary_key=True, autoincrement=True)
    started_at = Column(DateTime(timezone=True), nullable=False,
                        default=lambda: datetime.now(timezone.utc), index=True)
    duration = Column(Float, nullable=False, default=0.0)  # seconds, including the wait for approval
    session_id = Column(String, nullable=True, index=True)
    job_id = Column(String, nullable=True, index=True)
    agent_id = Column(String, nullable=True)
    flow_exec_id = Column(String, nullable=True, index=True)
    tool = Column(String, nullable=False, index=True)
    args_json = Column(Text, nullable=False, default="{}")
    # None: no approval needed; else the decision (approved, rejected, expired, cancelled)
    approval = Column(String, nullable=True)
    executed = Column(Boolean, nullable=False, default=False)  # False: refused before running
    is_error = Column(Boolean, nullable=False, default=False)
    result = Column(Text, nullable=True)  # shortened, see tool_call_log.RESULT_CHARS
