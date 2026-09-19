from datetime import datetime, timezone
from sqlalchemy import Column, String, Text, JSON, DateTime, func
from visual_agent_forge.backend.models.chat import Base


class AgentJob(Base):
    __tablename__ = "agent_jobs"

    id = Column(String, primary_key=True)  # job-{session_id} oder UUID
    session_id = Column(String, index=True, nullable=False)
    agent_id = Column(String, nullable=False)
    status = Column(String, default="started", nullable=False)  # started, completed, error

    # Speichert NUR das finale Resultat für Folgeschritte/Orchestrierung
    result = Column(JSON, nullable=True)
    error_message = Column(Text, nullable=True)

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