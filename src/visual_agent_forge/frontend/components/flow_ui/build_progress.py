"""
Visual Agent Forge - Build progress
===================================
The rounds of a "Build a flow" run as lines for the builder panel: what
ran, how long, and for each check how many errors it found. Pure: it reads
a FlowRunState, so the panel only draws.

Steps of a changed copy of the flow show under their own name; the
conditions that decide on another round are left out (their branch's steps
show instead).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from visual_agent_forge.frontend.components.flow_ui import step_telemetry
from visual_agent_forge.schemas.flow_runs import FlowRunState, StepRunStatus

BUILD_FLOW = "vaf_build_flow"
_LABELS = {"blocks": "Building blocks", "draft": "Draft", "review_input": "Facts for the review",
           "design_review": "Design review", "result": "Result"}
_NUMBERED = re.compile(r"^(check|correction)_(\d+)$")


@dataclass
class ProgressLine:
    label: str
    status: StepRunStatus
    detail: str = ""


def progress(run: FlowRunState) -> list[ProgressLine]:
    lines = []
    for state in run.steps.values():
        if state.step_type == "condition":
            continue
        numbered = _NUMBERED.match(state.step_id)
        if numbered:
            label = f"{numbered.group(1).capitalize()} {numbered.group(2)}"
        else:
            label = _LABELS.get(state.step_id, state.name or state.step_id)
        details = []
        if state.duration is not None:
            details.append(f"{state.duration:.0f} s")
        if state.step_type == "agent" and state.model:
            details.append(state.model)
        if step_telemetry.short(state.telemetry):
            details.append(step_telemetry.short(state.telemetry))
        result = state.result if isinstance(state.result, dict) else {}
        if state.step_id.startswith("check") and "errors" in result:
            details.append("no errors" if not result["errors"] else f"{result['errors']} error(s)")
        if state.error:
            details.append(state.error.splitlines()[0][:120])
        lines.append(ProgressLine(label, state.status, " · ".join(details)))
    return lines
