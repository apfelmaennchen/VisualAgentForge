"""
Visual Agent Forge - Trigger Panel
==================================
The flow's triggers in the run view: each with a switch (off until a
person switches it on), when it fires next, a test fire and what it did
last. The triggers themselves are written in the flow file.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

from nicegui import ui

from visual_agent_forge.schemas.triggers import TriggerFireInfo, TriggerInfo

OUTCOME_COLOR = {"started": "positive", "skipped": "grey-6", "failed": "negative", "claimed": "grey-5"}


def when(value: datetime | None) -> str:
    """'Mon 05.10. 07:00' in this computer's time."""
    return f"{value.astimezone():%a %d.%m. %H:%M}" if value else ""


def describe(info: TriggerInfo) -> str:
    return f"every {info.spec}" if info.kind == "every" else f"schedule {info.spec}"


def fire_text(fire: TriggerFireInfo, outcome: bool = True) -> str:
    """'started for Mon 05.10. 07:00', 'skipped by hand: <reason>'; without
    the outcome next to its badge."""
    how = "by hand" if fire.manual else f"for {when(fire.planned_at)}"
    text = f"{fire.outcome} {how}" if outcome else how
    return text + (f": {fire.reason}" if fire.reason else "")


class TriggerPanel:
    def __init__(self, api_client: Any, on_run_started: Callable[[str], Awaitable[None]]) -> None:
        self.api_client = api_client
        self.on_run_started = on_run_started
        self.flow_id: str | None = None
        self.box: ui.expansion | None = None
        self.body: ui.column | None = None

    def render(self) -> None:
        self.box = ui.expansion("TRIGGERS", icon="schedule", value=False).classes(
            "w-full border border-slate-200 rounded-lg bg-white text-xs font-bold text-slate-700 shadow-xs"
        )
        with self.box:
            self.body = ui.column().classes("w-full gap-2 p-2 font-normal")
        self.box.set_visibility(False)

    async def load(self, flow_id: str | None, has_triggers: bool) -> None:
        self.flow_id = flow_id
        if not self.box:
            return
        self.box.set_visibility(bool(flow_id and has_triggers))
        if flow_id and has_triggers:
            await self.refresh()

    async def refresh(self) -> None:
        if not self.flow_id or not self.body:
            return
        infos, err = await self.api_client.flows.triggers(self.flow_id)
        self.body.clear()
        with self.body:
            if err:
                ui.label(f"Triggers: {err}").classes("text-xs text-rose-600")
                return
            for info in infos or []:
                self._row(info)
            ui.label("Triggers are written in the flow file (triggers:) and fire while VAF runs; "
                     "each one stays off until you switch it on.").classes("text-[10px] text-slate-400")
        if self.box:
            on = sum(1 for info in infos or [] if info.enabled)
            self.box.props(f'label="TRIGGERS · {on} of {len(infos or [])} on"')

    def _row(self, info: TriggerInfo) -> None:
        with ui.column().classes("w-full gap-0.5 border-b border-slate-100 pb-2"):
            with ui.row().classes("w-full items-center gap-2 no-wrap"):
                ui.switch(value=info.enabled, on_change=lambda e, i=info: self._toggle(i, e.value)).props(
                    "dense" + (" disable" if info.problem else "")
                ).tooltip("Switch on: the trigger fires at its planned times while VAF runs")
                with ui.column().classes("gap-0 flex-1 min-w-0"):
                    ui.label(f"{info.id} · {describe(info)}").classes("text-xs font-mono text-slate-800 truncate")
                    if info.problem:
                        ui.label(info.problem).classes("text-xs text-rose-600")
                    elif info.enabled and info.next_fire:
                        ui.label(f"next: {when(info.next_fire)}").classes("text-xs text-slate-600")
                    else:
                        ui.label("off").classes("text-xs text-slate-400")
                ui.button(icon="bolt", on_click=lambda i=info: self._fire(i)).props(
                    "flat round dense size=sm color=primary"
                ).tooltip("Fire now: a test run with the trigger's inputs, on or off")
            details = []
            if info.inputs:
                details.append("inputs " + ", ".join(f"{k}={v}" for k, v in info.inputs.items()))
            details.append(f"session {info.session}" if info.session else "a new session per run")
            ui.label(" · ".join(details)).classes("text-[10px] text-slate-500 truncate w-full")
            if info.recent:
                last = info.recent[0]
                with ui.row().classes("w-full items-center gap-1 no-wrap"):
                    ui.badge(last.outcome, color=OUTCOME_COLOR.get(last.outcome, "grey-6")).classes("text-[10px]")
                    label = ui.label(f"{when(last.fired_at)} · {fire_text(last, outcome=False)}").classes(
                        "text-[10px] text-slate-500 truncate flex-1"
                    ).tooltip("\n".join(f"{when(f.fired_at)} · {fire_text(f)}" for f in info.recent))
                    if last.execution_id:
                        label.classes("cursor-pointer hover:underline").on(
                            "click", lambda e, x=last.execution_id: self.on_run_started(x))

    async def _toggle(self, info: TriggerInfo, enabled: bool) -> None:
        if enabled == info.enabled:
            return
        _, err = await self.api_client.flows.set_trigger(info.flow_id, info.id, enabled)
        if err:
            ui.notify(f"Trigger '{info.id}': {err}", color="negative")
        await self.refresh()

    async def _fire(self, info: TriggerInfo) -> None:
        fire, err = await self.api_client.flows.fire_trigger(info.flow_id, info.id)
        if err or fire is None:
            ui.notify(f"Trigger '{info.id}': {err}", color="negative")
        elif fire.outcome == "started" and fire.execution_id:
            ui.notify(f"Trigger '{info.id}' started a run.", color="positive")
            await self.on_run_started(fire.execution_id)
        else:
            ui.notify(f"Trigger '{info.id}': {fire_text(fire)}", color="warning", multi_line=True)
        await self.refresh()
