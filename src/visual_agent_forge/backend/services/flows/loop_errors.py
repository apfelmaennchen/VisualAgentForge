"""
Visual Agent Forge - Loops that drop failed items before a pairing
==================================================================
`on_error: continue` leaves a failed item out of a loop's results. A
script that pairs those results with the list the loop went over, by
position, then puts every result after the failure on the wrong entry,
and the output looks right (qwen4's *sources*, 2026-12-04: ratings of
web pages joined with the pages by index). `collect` keeps the failed
item's place as {error, failed_step, item}, so the pairing holds and the
script can skip or name it.

Reported: a `continue` loop whose results a later script step gets
together with the list the loop goes over (the same `steps.x[.field]` or
`inputs.x`). Whether the script pairs them by position the check cannot
see; with `collect` nothing is lost either way, so it is an error that a
correction round fixes.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

from visual_agent_forge.schemas.flows import FlowConfig, FlowProblem, FlowStep

_REF = re.compile(r"\b(?:steps\.(\w+)(?:\.(\w+))?|inputs\.(\w+))")


def _refs(value: Any) -> set[str]:
    """steps.x, steps.x.field and inputs.x named anywhere in a value."""
    found: set[str] = set()
    if isinstance(value, str):
        for step, field, flow_input in _REF.findall(value):
            if step:
                found.add(f"steps.{step}")
                if field:
                    found.add(f"steps.{step}.{field}")
            else:
                found.add(f"inputs.{flow_input}")
    elif isinstance(value, dict):
        for item in value.values():
            found |= _refs(item)
    elif isinstance(value, list):
        for item in value:
            found |= _refs(item)
    return found


def _source(over: Any) -> str | None:
    """The list a loop goes over, as the most precise reference."""
    refs = _refs(over)
    return max(refs, key=len) if refs else None


def _walk(steps: list[FlowStep], path: tuple[int | str, ...] = ()) -> Iterator[tuple[FlowStep, tuple[int | str, ...]]]:
    for index, step in enumerate(steps):
        here = path + (index,)
        yield step, here
        for name in ("steps", "then_steps", "else_steps"):
            nested = getattr(step, name, None)
            if isinstance(nested, list):
                yield from _walk(nested, here + (name,))


def problems(flow: FlowConfig) -> list[FlowProblem]:
    all_steps = list(_walk(flow.steps))
    scripts = [(step, _refs(step.inputs)) for step, _ in all_steps if step.type.value == "script"]
    found: list[FlowProblem] = []
    for loop, path in all_steps:
        if loop.type.value != "loop" or loop.on_error != "continue":
            continue
        source = _source(loop.loop_over if loop.loop_over is not None else loop.over)
        if not source:
            continue
        for script, refs in scripts:
            if f"steps.{loop.id}" in refs and source in refs:
                found.append(FlowProblem(
                    severity="error", step_id=loop.id, step_path=list(path), field="on_error",
                    message=(f"Loop '{loop.id}' leaves failed items out (on_error: continue), and script step "
                             f"'{script.id}' gets its results together with {source}, the list it goes over: "
                             "paired by position, every result after a failed item lands on the wrong entry. "
                             "Use on_error: collect (a failed item keeps its place as {error, failed_step, item}; "
                             "the script skips or names it)."),
                ))
                break
    return found
