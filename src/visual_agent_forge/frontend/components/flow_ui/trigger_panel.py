"""
Visual Agent Forge - Trigger Panel
==================================
The flow's triggers in the run view: each with a switch (off until a
person switches it on), when it fires next, a test fire and what it did
last. The triggers themselves are written in the flow file.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

from nicegui import ui

from visual_agent_forge.schemas.triggers import TriggerEvent, TriggerFireInfo, TriggerInfo

RECONNECT_SECONDS = 3  # the event stream ended (the server restarted): listen again
OUTCOME_COLOR = {"started": "positive", "skipped": "grey-6", "failed": "negative", "claimed": "grey-5"}


def when(value: datetime | None) -> str:
    """'Mon 05.10. 07:00' in this computer's time."""
    return f"{value.astimezone():%a %d.%m. %H:%M}" if value else ""


def describe(info: TriggerInfo) -> str:
    if info.kind == "knowledge":
        where = "the knowledge base" if info.spec == "." else f"knowledge/{info.spec}"
        return f"documents in {where}" + (f" ({', '.join(info.pattern)})" if info.pattern else "")
    if info.kind == "after":
        other = "any other flow" if info.spec == "*" else info.spec
        return f"after {other} · {' or '.join(info.statuses)}"
    if info.kind == "webhook":
        return f"webhook · {info.spec}"
    if info.kind == "watch":
        return f"watch {info.spec}" + (f" · when {info.when}" if info.when else " · on a change")
    if info.kind == "mail":
        return (f"mail {info.spec}" + (f" · {info.search}" if info.search else "")
                + (f" · from {', '.join(info.senders)} (DKIM)" if info.senders else "")
                + (f" → {info.move_to}" if info.move_to else ""))
    if info.kind == "folder":
        names = f" ({', '.join(info.pattern)})" if info.pattern else ""
        return f"folder .forge/inbox/{info.spec}{names}" + (" · moves files" if info.move else "")
    return f"every {info.spec}" if info.kind == "every" else f"schedule {info.spec}"


def state_text(info: TriggerInfo) -> str:
    """What it does now: 'next: …', 'watching …', 'off'."""
    if not info.enabled:
        return "off"
    if info.kind == "knowledge":
        waiting = f" · {info.waiting} waiting" if info.waiting else ""
        return f"waiting for documents to be indexed{waiting}"
    if info.kind == "after":
        waiting = f" · {info.waiting} waiting" if info.waiting else ""
        other = "other flows" if info.spec == "*" else info.spec
        return f"waiting for runs of {other} to end{waiting}"
    if info.kind == "webhook":
        return "waiting for calls of its URL"
    if info.kind == "watch":
        waiting = f" · {info.waiting} waiting" if info.waiting else ""
        last = f" · looked {info.last_look.astimezone():%H:%M}" if info.last_look else ""
        return f"checking every {info.poll}{last}{waiting}"
    if info.kind == "mail":
        waiting = f" · {info.waiting} mail{'s' if info.waiting != 1 else ''} waiting" if info.waiting else ""
        return f"checking '{info.spec}' every {info.poll}{waiting}"
    if info.kind == "folder":
        waiting = f" · {info.waiting} file{'s' if info.waiting != 1 else ''} waiting" if info.waiting else ""
        return f"watching .forge/inbox/{info.spec}/{waiting}"
    return f"next: {when(info.next_fire)}" if info.next_fire else "on"


def fire_text(fire: TriggerFireInfo, outcome: bool = True) -> str:
    """'started for Mon 05.10. 07:00', 'skipped by hand: <reason>'; without
    the outcome next to its badge."""
    if fire.subject:
        how = f"{fire.subject}" + (" (by hand)" if fire.manual else "")
    else:
        how = "by hand" if fire.manual else f"for {when(fire.planned_at)}"
    text = f"{fire.outcome} {how}" if outcome else how
    return text + (f": {fire.reason}" if fire.reason else "")


class TriggerPanel:
    def __init__(self, api_client: Any, on_run_started: Callable[[str], Awaitable[None]],
                 on_triggered_run: Callable[[str], Awaitable[None]] | None = None) -> None:
        self.api_client = api_client
        self.on_run_started = on_run_started  # a run to show: a test fire, a click on a fire
        self.on_triggered_run = on_triggered_run  # a run a trigger started on its own
        self.flow_id: str | None = None
        self.box: ui.expansion | None = None
        self.body: ui.column | None = None
        self._shown = ""  # what is drawn, so a refresh without changes draws nothing
        self._listener: asyncio.Task | None = None
        # Events the listener received, applied by the page's timer: a task
        # outside a click has no page context to draw or notify in
        self._events: list[TriggerEvent] = []
        self._stale = False
        self.open_first = False  # the panel opens on the first flow shown

    def render(self) -> None:
        self.box = ui.expansion("TRIGGERS", icon="schedule", value=False).classes(
            "w-full border border-slate-200 rounded-lg bg-white text-xs font-bold text-slate-700 shadow-xs"
        )
        with self.box:
            self.body = ui.column().classes("w-full gap-2 p-2 font-normal")
        self.box.set_visibility(False)
        ui.timer(0.3, self._apply)

    async def load(self, flow_id: str | None, has_triggers: bool) -> None:
        self.flow_id = flow_id
        self._shown = ""
        self.stop()
        if not self.box:
            return
        self.box.set_visibility(bool(flow_id and has_triggers))
        if flow_id and has_triggers and self.open_first:
            self.open_first = False
            self.box.set_value(True)
        if flow_id and has_triggers:
            # Fires happen without a click (a file, a schedule): the server says when
            self._listener = asyncio.create_task(self._listen(flow_id))
            await self.refresh()

    def stop(self) -> None:
        if self._listener:
            self._listener.cancel()
            self._listener = None
        self._events.clear()

    async def _listen(self, flow_id: str) -> None:
        with contextlib.suppress(asyncio.CancelledError):
            while self.flow_id == flow_id:
                async for event in self.api_client.flows.trigger_events(flow_id):
                    self._events.append(event)
                # Ended: the server restarted; what happened meanwhile is read again
                await asyncio.sleep(RECONNECT_SECONDS)
                self._stale = True

    async def _apply(self) -> None:
        if not (self._events or self._stale):
            return
        events, self._events, self._stale = self._events, [], False
        await self.refresh()
        if self.on_triggered_run:
            for event in events:
                if event.outcome == "started" and event.execution_id:
                    await self.on_triggered_run(event.execution_id)

    async def refresh(self) -> None:
        if not self.flow_id or not self.body:
            return
        infos, err = await self.api_client.flows.triggers(self.flow_id)
        shown = err or "|".join(info.model_dump_json() for info in infos or [])
        if shown == self._shown:
            return
        self._shown = shown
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
                ).tooltip("Switch on: while VAF runs, the trigger starts the flow "
                          + {"folder": "for every new file", "mail": "for every new mail",
                             "watch": "when its tool finds something",
                             "webhook": "when its secret URL is called",
                             "after": "when a run of the other flow ends",
                             "knowledge": "when a new or changed document is indexed"}.get(
                              info.kind, "at its planned times"))
                with ui.column().classes("gap-0 flex-1 min-w-0"):
                    ui.label(f"{info.id} · {describe(info)}").classes("text-xs font-mono text-slate-800 truncate")
                    if info.problem:
                        ui.label(info.problem).classes("text-xs text-rose-600")
                    else:
                        ui.label(state_text(info)).classes(
                            "text-xs " + ("text-slate-600" if info.enabled else "text-slate-400"))
                    if info.enabled and info.url:
                        self._url_row(info)
                    if info.enabled and info.last_error:
                        ui.label(info.last_error).classes("w-full text-xs text-amber-700 truncate").tooltip(info.last_error)
                    elif info.enabled and info.last_value:
                        ui.label(f"last result: {info.last_value}").classes(
                            "w-full text-[10px] font-mono text-slate-500 truncate").tooltip(info.last_value)
                ui.button(icon="bolt", on_click=lambda i=info: self._fire(i)).props(
                    "flat round dense size=sm color=primary"
                ).tooltip("Fire now: a test run with the trigger's inputs, on or off"
                          + {"folder": " (the oldest new file in the folder)",
                             "mail": " (the newest matching mail; it is not marked or moved)",
                             "watch": " (calls the tool now: with items the next new one, counted as seen; "
                                      "else if the condition holds; says what it returned if nothing fires)",
                             "webhook": " (with the trigger's example as body)",
                             "after": " (as if the newest matching run had just ended)",
                             "knowledge": " (the most recently indexed document)"}.get(
                                 info.kind, ""))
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

    def _url_row(self, info: TriggerInfo) -> None:
        """The hook URL: copy, a new one. It is a secret: shown here only."""
        with ui.row().classes("w-full items-center gap-1 no-wrap"):
            ui.label(info.url or "").classes("text-[10px] font-mono text-slate-600 truncate flex-1").tooltip(
                "Its secret URL: whoever has it can start this flow. Senders outside this computer need "
                "a tunnel or reverse proxy (VAF_PUBLIC_URL), see the Triggers docs.")
            ui.button(icon="content_copy", on_click=lambda u=info.url: self._copy(u)).props(
                "flat round dense size=xs").tooltip("Copy the URL")
            ui.button(icon="autorenew", on_click=lambda i=info: self._rotate(i)).props(
                "flat round dense size=xs color=warning").tooltip("New URL: the old one stops working")

    @staticmethod
    def _copy(url: str | None) -> None:
        ui.clipboard.write(url or "")
        ui.notify("URL copied.", color="positive")

    async def _rotate(self, info: TriggerInfo) -> None:
        _, err = await self.api_client.flows.rotate_trigger(info.flow_id, info.id)
        if err:
            ui.notify(f"Trigger '{info.id}': {err}", color="negative")
        else:
            ui.notify("New URL; the old one no longer works.", color="warning")
        await self.refresh()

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
