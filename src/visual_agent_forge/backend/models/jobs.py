"""One row per agent job (chat message, task run, flow step, sub-agent):
its status and final result. The turn itself is in the session history."""

from datetime import datetime, timezone

from sqlalchemy import JSON, Column, DateTime, Integer, String, Text, func

from visual_agent_forge.backend.models.chat import Base
from visual_agent_forge.schemas.jobs import JOB_STARTED


class AgentJob(Base):
    __tablename__ = "agent_jobs"

    id = Column(String, primary_key=True)  # job-<random hex>
    session_id = Column(String, index=True, nullable=False)
    agent_id = Column(String, nullable=False)
    status = Column(String, default=JOB_STARTED, nullable=False)  # see schemas/jobs.py

    # Only the final result (for flow steps and sub-agents); the steps are in the history
    result = Column(JSON, nullable=True)
    error_message = Column(Text, nullable=True)
    # The process that runs the job (server or `vaf` CLI), see core/processes.py
    pid = Column(Integer, nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now()
    )
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now()
    )