"""
Visual Agent Forge - Flow Trigger Contracts
===========================================
The triggers of a flow as the API shows them: what is in the flow file,
whether it is switched on, when it fires next and what it did.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

FireOutcome = Literal["claimed", "started", "skipped", "failed"]


class TriggerFireInfo(BaseModel):
    planned_at: datetime = Field(..., description="The slot it fired for (the time of a manual fire)")
    fired_at: datetime
    manual: bool = Field(default=False, description="Fired by hand (Fire now), not by its schedule")
    outcome: FireOutcome
    reason: str | None = Field(default=None, description="Why it was skipped or failed")
    execution_id: str | None = Field(default=None, description="The run it started")
    subject: str | None = Field(default=None, description="Folder and mail triggers: the file or mail it fired for")


class TriggerInfo(BaseModel):
    flow_id: str
    id: str
    kind: Literal["schedule", "every", "folder", "mail", "watch", "webhook", "after", "knowledge"]
    spec: str = Field(..., description="The cron expression, the interval or the folder as written")
    pattern: list[str] = Field(default_factory=list, description="Folder, knowledge: the file names it takes")
    move: bool = Field(default=False, description="Folder: files are moved into the run, not copied")
    search: str | None = Field(default=None, description="Mail: the IMAP search that narrows the mails")
    poll: str | None = Field(default=None, description="Mail and watch: how often it looks, e.g. '2m'")
    move_to: str | None = Field(default=None, description="Mail: where a mail goes once its run started")
    when: str | None = Field(default=None, description="Watch: the condition on the tool's result")
    last_look: datetime | None = Field(default=None, description="Watch: when the tool was last called")
    last_value: str | None = Field(default=None, description="Watch: the tool's last result, shortened")
    last_error: str | None = Field(default=None, description="Folder, mail, watch: the last look's error")
    url: str | None = Field(default=None, description="Webhook: its secret URL (made when first switched on)")
    statuses: list[str] = Field(default_factory=list, description="After: which ends of the other flow count")
    inputs: dict[str, Any] = Field(default_factory=dict)
    session: str | None = None
    catch_up: Literal["last", "none"] = "last"
    enabled: bool = False
    next_fire: datetime | None = Field(default=None, description="Next planned time while switched on")
    problem: str | None = Field(default=None, description="Why it cannot fire (e.g. an invalid schedule)")
    waiting: int = Field(default=0, description="Folder and mail: new files or mails waiting for the previous run to end")
    recent: list[TriggerFireInfo] = Field(default_factory=list, description="Latest fires, newest first")


class TriggerEvent(BaseModel):
    """Something a trigger of the flow did (GET /flows/{id}/triggers/stream):
    a fire with its outcome, or a change of what the panel shows (switched,
    files waiting, a watch's look) with outcome None. The run view reads the
    triggers again and follows a run that was started."""

    flow_id: str
    trigger_id: str
    outcome: FireOutcome | None = None
    execution_id: str | None = Field(default=None, description="The run it started")


class TriggerUpdateRequest(BaseModel):
    enabled: bool = Field(..., description="Switch the trigger on or off")


class ScheduledFire(BaseModel):
    """A switched-on trigger's next fire, for the dashboard."""

    flow_id: str
    trigger_id: str
    next_fire: datetime
