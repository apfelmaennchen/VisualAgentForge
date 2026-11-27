"""
Visual Agent Forge - Builder panel
==================================
The flow "Build a flow" (vaf_build_flow) beside the flow editor, in the
inspector: you describe the flow (or what to change), the run drafts,
checks and corrects, and you watch its rounds here; its result (the files
and the design checklist) takes the flow into the open editor, unsaved.

The open flow goes along as `current_flow` when it has steps, so the
builder changes what you see; a new, empty flow sends its name
(`flow_name`), so the builder's flow is that one. The last run of each flow is remembered per
project and browser, across reloads: closing the panel (or taking a task
over, or coming back later) and opening it again shows that run, and its
result goes into this flow.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import urlencode

from nicegui import ui

from visual_agent_forge.frontend.components.definition_files import take_over_buttons
from visual_agent_forge.frontend.components.flow_ui.build_progress import BUILD_FLOW, progress
from visual_agent_forge.schemas.flow_runs import FlowRunRequest, FlowRunState, FlowRunStatus, StepRunStatus

POLL_SECONDS = 1.5
_ICON = {
    StepRunStatus.PENDING: ("schedule", "text-slate-400"),
    StepRunStatus.RUNNING: ("autorenew", "text-sky-600 animate-spin"),
    StepRunStatus.COMPLETED: ("check_circle", "text-emerald-600"),
    StepRunStatus.FAILED: ("error", "text-rose-600"),
    StepRunStatus.CANCELLED: ("cancel", "text-slate-400"),
    StepRunStatus.AWAITING_INPUT: ("front_hand", "text-amber-600"),
}


class BuilderPanel:
    """One panel for one open flow: its request field, the running build's
    rounds (polled), and the result."""

    def __init__(
        self,
        api_client: Any,
        flow_id: str,
        current_flow: Callable[[], str],
        take_flow: Callable[[str], Awaitable[None]],
        last_runs: dict[str, str],
        flow_name: Callable[[], str] = lambda: "",
        on_run: Callable[[], None] = lambda: None,
    ) -> None:
        self.api_client = api_client
        self.flow_id = flow_id
        self.current_flow = current_flow
        self.take_flow = take_flow
        self.last_runs = last_runs
        self.flow_name = flow_name
        self.on_run = on_run
        self.execution_id: str | None = last_runs.get(flow_id)
        self.request: ui.textarea | None = None
        self.example_inputs: ui.textarea | None = None
        self.design_review: ui.checkbox | None = None
        self.body: ui.column | None = None
        # The poll timer lives outside `body`, which every refresh clears
        self.ticker: ui.element | None = None
        self.timer: ui.timer | None = None

    async def render(self, container: Any, on_close: Callable[[], None], on_file: Callable[[], Any]) -> None:
        container.clear()
        with container:
            with ui.row().classes("w-full items-center justify-between pb-2 border-b border-slate-200 flex-none"):
                with ui.row().classes("items-center gap-2"):
                    ui.label("BUILDER").classes("text-xs font-bold text-slate-400 tracking-wider")
                    ui.label(f"Build a flow · flows/{self.flow_id}.md").classes(
                        "text-[10px] font-mono text-slate-400")
                with ui.row().classes("items-center gap-0"):
                    ui.button(icon="description", on_click=on_file).props(
                        "flat round dense color=grey-7").tooltip("The flow file instead")
                    ui.button(icon="close", on_click=on_close).props(
                        "flat round dense color=grey-7").tooltip("Close panel")
            _, err = await self.api_client.flows.get(BUILD_FLOW)
            if err:
                ui.label(f"This project has no flow '{BUILD_FLOW}' (Build a flow). `vaf examples update` adds it; "
                         "vaf_builder also answers in the Workbench.").classes("text-xs text-amber-800 py-2")
                return
            self.request = ui.textarea(
                label="What should the flow do? Or what should change?",
                placeholder="The work step by step if you know it; a few lines of example data help.",
            ).props("outlined dense autogrow").classes("w-full text-sm")
            self.example_inputs = ui.textarea(
                label="Example inputs for a trial run (optional)",
                placeholder="file: rechnungen.csv",
            ).props("outlined dense autogrow").classes("w-full text-sm font-mono")
            self.example_inputs.tooltip("name: value lines, or just the value for the flow's first input (the file). "
                                        "The flow's inputs get these names, and a draft without "
                                        "errors runs on them: reading tools and its Python scripts for real, "
                                        "agents, sending and reviews as samples")
            self.design_review = ui.checkbox("Design review by a model (experimental)").props("dense").classes(
                "text-xs text-slate-600")
            self.design_review.tooltip("vaf_flow_reviewer answers the design checklist after the check: a second "
                                       "opinion beside the questions, slower; best with another model than "
                                       "vaf_flow_writer's")
            with ui.row().classes("w-full items-center gap-2"):
                ui.button("Build", icon="auto_awesome", on_click=self.start).props(
                    "unelevated no-caps color=primary dense")
                hint = ("Beside Build a flow itself: the result becomes a new flow, this one stays as it is."
                        if self.flow_id == BUILD_FLOW else
                        "The flow in the editor goes along when it has steps; the result goes into it, unsaved.")
                ui.label(hint).classes("text-[11px] text-slate-500 flex-1")
            self.ticker = ui.element().classes("hidden")
            self.body = ui.column().classes("w-full flex-1 min-h-0 overflow-y-auto gap-2")
        if self.execution_id:
            await self.refresh()

    def dispose(self) -> None:
        if self.timer is not None:
            self.timer.cancel()
            self.timer = None

    async def start(self) -> None:
        text = (self.request.value or "").strip() if self.request else ""
        if not text:
            ui.notify("Describe the flow first.", color="warning")
            return
        inputs = {"request": text, "current_flow": self.current_flow() or "", "flow_name": self.flow_name() or "",
                  "example_inputs": (self.example_inputs.value or "") if self.example_inputs else "",
                  "design_review": bool(self.design_review and self.design_review.value)}
        response, err, _ = await self.api_client.flows.run(BUILD_FLOW, FlowRunRequest(inputs=inputs))
        if err or response is None:
            ui.notify(f"Cannot start the builder: {err}", color="negative")
            return
        self.execution_id = self.last_runs[self.flow_id] = response.execution_id
        self.on_run()
        await self.refresh()

    async def cancel(self) -> None:
        if self.execution_id:
            await self.api_client.flows.cancel(self.execution_id)
            await self.refresh()

    async def refresh(self) -> None:
        if not self.execution_id or self.body is None or not self.body._is_safe_to_interact():
            self.dispose()
            return
        run, err = await self.api_client.flows.get_run(self.execution_id)
        if err or run is None:
            self.dispose()
            return
        self._draw(run)
        if run.status in (FlowRunStatus.RUNNING, FlowRunStatus.PAUSED):
            if self.timer is None:
                with self.ticker:
                    self.timer = ui.timer(POLL_SECONDS, self.refresh)
        else:
            self.dispose()

    def run_link(self) -> str:
        return "/?" + urlencode({"flow": BUILD_FLOW, "run": self.execution_id or ""})

    def _draw(self, run: FlowRunState) -> None:
        self.body.clear()
        with self.body:
            with ui.column().classes("w-full gap-0.5 bg-slate-50 border border-slate-200 rounded-md p-2"):
                for line in progress(run):
                    icon, color = _ICON.get(line.status, ("help", "text-slate-400"))
                    with ui.row().classes("w-full items-center gap-2 no-wrap"):
                        ui.icon(icon).classes(f"text-base {color}")
                        ui.label(line.label).classes("text-xs font-medium text-slate-700")
                        ui.label(line.detail).classes("text-[11px] text-slate-500 truncate")
                with ui.row().classes("w-full items-center justify-end gap-1 pt-1"):
                    # Every card, the instructions and tool calls, the run record:
                    # in a second tab, so the editor here stays as it is
                    ui.button("Open the build run", icon="open_in_new",
                              on_click=lambda: ui.navigate.to(self.run_link(), new_tab=True)).props(
                        "flat dense no-caps color=primary size=sm").tooltip(
                        "The run of Build a flow in Flows, in a new tab: each step with what went in and "
                        "came out, the model's instructions and answers, the run record")
                    if run.status is FlowRunStatus.RUNNING:
                        ui.button("Stop", icon="stop", on_click=self.cancel).props(
                            "flat dense no-caps color=negative size=sm")
            if run.status is FlowRunStatus.FAILED:
                ui.label(f"The build stopped: {run.error}").classes("text-xs text-rose-700")
            if run.status is FlowRunStatus.COMPLETED and isinstance(run.output, str):
                with ui.column().classes("w-full gap-1"):
                    take_over_buttons(run.output, on_flow=self.take_flow, api_client=self.api_client)
                ui.markdown(run.output).classes(
                    "w-full text-sm text-slate-800 bg-white border border-slate-200 rounded-md p-3 "
                    "break-words overflow-x-auto")
