"""
Visual Agent Forge - Database Models for Flow Triggers
======================================================
What a trigger in a flow file cannot say itself: whether it is switched on
(a flow copied or pulled from git never starts by surprise) and what it
did. A fire is recorded under its planned time, unique per trigger: the
process whose insert succeeds starts the run, every other one (a second
server on the same project) skips that slot. The same rows are the log.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from visual_agent_forge.backend.models import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class TriggerState(Base):
    __tablename__ = "trigger_states"

    flow_id: Mapped[str] = mapped_column(String, primary_key=True)
    trigger_id: Mapped[str] = mapped_column(String, primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # When it was switched on: an interval counts from here, and nothing
    # before it is caught up
    enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # The latest planned time handled (fired, skipped or taken by another process)
    last_planned: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # How far a mail trigger has read: "<UIDVALIDITY>:<last UID>"
    cursor: Mapped[str | None] = mapped_column(String, nullable=True)
    # A webhook trigger's secret: the last part of its URL. Kept when the
    # trigger is switched off and on (senders keep working), new on request
    token: Mapped[str | None] = mapped_column(String, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class TriggerFire(Base):
    __tablename__ = "trigger_fires"
    __table_args__ = (UniqueConstraint("flow_id", "trigger_id", "planned_at", name="uq_trigger_fire"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    flow_id: Mapped[str] = mapped_column(String, index=True, nullable=False)
    trigger_id: Mapped[str] = mapped_column(String, nullable=False)
    planned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    fired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    manual: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # claimed → started | skipped | failed
    outcome: Mapped[str] = mapped_column(String, default="claimed", nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    execution_id: Mapped[str | None] = mapped_column(String, nullable=True)
    pid: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # What it fired for besides a time, e.g. the file of a folder trigger
    subject: Mapped[str | None] = mapped_column(String, nullable=True)


class TriggerSeen(Base):
    """Files a folder trigger has handled (or found when it was switched
    on), by name, size and time: a file replaced by a new one counts as new.
    The unique key is the folder's fire key, as the planned time is for a
    schedule."""

    __tablename__ = "trigger_seen"
    __table_args__ = (UniqueConstraint("flow_id", "trigger_id", "key", name="uq_trigger_seen"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    flow_id: Mapped[str] = mapped_column(String, index=True, nullable=False)
    trigger_id: Mapped[str] = mapped_column(String, nullable=False)
    key: Mapped[str] = mapped_column(String, nullable=False)
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
