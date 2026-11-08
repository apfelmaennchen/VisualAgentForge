"""
Visual Agent Forge - Approval Card
==================================
Shows a tool call that waits for a person's approval (an "approval" step
of a job, see StepApproval): what the agent wants to do, with Approve /
Reject and an optional note for the agent. After the decision, or in the
history, it shows the outcome.

Used by the live step views of the chat and the flow run view, and for
past turns (without buttons).
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any

from nicegui import ui

# (job_id, approval_id, approved, comment) -> error text or None
Decider = Callable[[str, str, bool, str | None], Awaitable[str | None]]

STATUS = {
    # status: (label, icon, classes)
    "pending": ("Waiting for your approval", "gpp_maybe", "border-amber-400 bg-amber-50"),
    "approved": ("Approved", "verified_user", "border-emerald-300 bg-emerald-50/60"),
    "rejected": ("Rejected", "block", "border-rose-300 bg-rose-50/60"),
    "expired": ("Not decided in time - not executed", "timer_off", "border-slate-300 bg-slate-50"),
    "cancelled": ("Job stopped - not executed", "cancel", "border-slate-300 bg-slate-50"),
}

MAX_VALUE_CHARS = 4000


def describe_args(tool: str, args: dict[str, Any]) -> list[tuple[str, str]]:
    """(label, text) rows of the call, most important first; long values
    are shortened for display (the full call is what gets executed)."""
    order = {
        "smtp_send_email": ["to_addresses", "cc_addresses", "subject", "attachments", "body"],
        "generic_api_request": ["method", "url", "params", "json_body"],
    }.get(tool, [])
    keys = [k for k in order if k in args] + [k for k in args if k not in order]
    rows = []
    for key in keys:
        value = args[key]
        if value in (None, "", [], {}):
            continue
        if isinstance(value, list) and all(isinstance(v, str) for v in value):
            text = ", ".join(value)
        elif isinstance(value, (dict, list)):
            text = json.dumps(value, ensure_ascii=False, indent=2)
        else:
            text = str(value)
        if len(text) > MAX_VALUE_CHARS:
            text = text[:MAX_VALUE_CHARS] + f"\n… ({len(text) - MAX_VALUE_CHARS} more characters)"
        rows.append((key.replace("_", " "), text))
    return rows


class ApprovalCard:
    def __init__(self, step: dict[str, Any], on_decide: Decider | None = None) -> None:
        self._on_decide = on_decide
        self._status: str | None = None
        self.container = ui.column().classes("w-full gap-2 p-3 border rounded-xl my-1")
        self.update(step)

    def update(self, step: dict[str, Any]) -> None:
        """Re-renders when the status changes (the text of a pending card,
        e.g. a note being typed, is kept otherwise)."""
        status = str(step.get("status") or "pending")
        if status == self._status:
            return
        self._status = status
        label, icon, classes = STATUS.get(status, STATUS["pending"])
        self.container.classes(replace=f"w-full gap-2 p-3 border rounded-xl my-1 {classes}")
        self.container.clear()
        with self.container:
            with ui.row().classes("items-center gap-2 no-wrap"):
                ui.icon(icon).classes("text-lg text-slate-700")
                ui.label(f"{label}: {step.get('tool')}").classes("text-sm font-bold text-slate-800")
            if step.get("reason"):
                # Why a tool that usually runs unasked asks this time
                ui.label(str(step["reason"])).classes("text-xs text-amber-900")
            with ui.column().classes("w-full gap-1"):
                for name, text in describe_args(str(step.get("tool")), step.get("args") or {}):
                    with ui.row().classes("w-full gap-2 no-wrap items-start"):
                        ui.label(name).classes("w-24 flex-none text-[11px] font-semibold uppercase text-slate-500 pt-0.5")
                        ui.label(text).classes("flex-1 min-w-0 text-xs text-slate-800 whitespace-pre-wrap break-words")
            if step.get("comment"):
                ui.label(f"Note: {step['comment']}").classes("text-xs italic text-slate-600")
            if status == "pending" and self._on_decide is not None:
                self._render_buttons(step)

    def _render_buttons(self, step: dict[str, Any]) -> None:
        note = ui.input(placeholder="Optional note for the agent (e.g. why not)").props(
            "dense outlined clearable"
        ).classes("w-full text-xs")
        with ui.row().classes("w-full justify-end gap-2"):
            reject = ui.button("Reject", icon="block").props("outline dense color=negative no-caps")
            approve = ui.button("Approve", icon="check").props("unelevated dense color=positive no-caps")

        async def decide(approved: bool) -> None:
            approve.disable()
            reject.disable()
            err = await self._on_decide(str(step.get("job_id")), str(step.get("approval_id")), approved, note.value)
            if err:
                ui.notify(err, color="negative", multi_line=True)
                approve.enable()
                reject.enable()

        approve.on_click(lambda: decide(True))
        reject.on_click(lambda: decide(False))
