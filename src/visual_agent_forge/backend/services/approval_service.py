"""
Visual Agent Forge - Tool Approvals
===================================
Pending approvals of sensitive tool calls (e.g. sending an email).

The ToolExecutor runs inside the job's worker thread and blocks there
until a person decides; the decision arrives through the API on the event
loop. The registry connects both sides with a threading.Event per approval
and is safe to use from any thread.

Without a UI in the process (the `vaf` CLI) nobody could decide, and a job
would wait for the timeout. The CLI therefore installs a `decider`: it asks
in the terminal, or rejects at once when run unattended (cron).
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable


@dataclass
class ApprovalDecision:
    approved: bool
    comment: str | None = None
    # pending -> approved | rejected | expired (timeout) | cancelled (job stopped)
    status: str = "pending"


@dataclass
class PendingApproval:
    approval_id: str
    job_id: str
    tool: str
    args: dict[str, Any]
    reason: str | None = None  # why it asks when the tool alone would not
    event: threading.Event = field(default_factory=threading.Event)
    decision: ApprovalDecision | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class ApprovalRegistry:
    def __init__(self) -> None:
        self._pending: dict[str, PendingApproval] = {}
        # (tool, args, reason) -> decision; set by the CLI, None = wait for the UI
        self.decider: Callable[[str, dict[str, Any], str | None], ApprovalDecision] | None = None
        self._lock = threading.Lock()

    def register(self, job_id: str, tool: str, args: dict[str, Any], reason: str | None = None) -> PendingApproval:
        pending = PendingApproval(approval_id=uuid.uuid4().hex[:12], job_id=job_id, tool=tool, args=args,
                                  reason=reason)
        with self._lock:
            self._pending[pending.approval_id] = pending
        return pending

    def pending(self, job_id: str | None = None) -> list[PendingApproval]:
        with self._lock:
            return [p for p in self._pending.values() if job_id is None or p.job_id == job_id]

    def decide(self, job_id: str, approval_id: str, approved: bool, comment: str | None = None) -> bool:
        """Records a person's decision; False if there is no such pending approval."""
        with self._lock:
            pending = self._pending.get(approval_id)
            if pending is None or pending.job_id != job_id or pending.event.is_set():
                return False
            pending.decision = ApprovalDecision(
                approved=approved,
                comment=(comment or "").strip() or None,
                status="approved" if approved else "rejected",
            )
            pending.event.set()
            return True

    def remove(self, approval_id: str) -> None:
        with self._lock:
            self._pending.pop(approval_id, None)


approval_registry = ApprovalRegistry()
