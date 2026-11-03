"""
Visual Agent Forge - Watch Trigger
==================================
A watch trigger calls a read-only tool every so often (the probe) and starts
the flow on what it finds. One trigger kind for every "when X happens in Y":
a stock level (generic_api_request), a changed web page (scrape_website),
new entries of a list, a value in a table. New systems need a read-only
tool, not a new trigger kind.

What counts as an event (evaluate):

- `items`: one candidate per list element (`item`), else one for the whole
  result (`data`).
- `when`: the candidate fires while the condition holds, once; it fires
  again only after the condition was false for it (an edge, not a level:
  "stock below 10" starts one run, not one per look).
- `once_per`: what makes two candidates the same event (`item.id`,
  `data.version`). Default: the item itself, or for a condition the
  condition (one state), or without a condition the whole result.
- Without `when`, the first look is the baseline: what is there when the
  trigger is switched on is not new. With `when`, a condition that already
  holds fires on the first look.

The expressions are the flows' Jinja (sandboxed, InputResolverService).

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from visual_agent_forge.backend.forge.tools import ToolExecutor, get_all_tools_map
from visual_agent_forge.backend.forge.tools.tool_executor import JSON_OUTPUT_KEY, needs_approval
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.flows.input_resolver_service import InputResolverService
from visual_agent_forge.schemas.flows import FlowTrigger

PREVIEW_CHARS = 300
MAX_KEY_CHARS = 200
# A condition without once_per is one state: true or not
CONDITION_KEY = "condition"

resolver = InputResolverService()


@dataclass
class Candidate:
    key: str
    context: dict[str, Any]
    fires: bool  # the condition holds (or there is none)
    label: str


@dataclass
class Look:
    """What one look found: candidates and the result's fingerprint."""

    data: Any
    digest: str
    candidates: list[Candidate] = field(default_factory=list)


def check_tool(trigger: FlowTrigger) -> Any:
    """The watch's tool, if a trigger may call it unattended; ValueError
    with the reason otherwise."""
    spec = trigger.watch
    assert spec is not None
    tool = get_all_tools_map().get(spec.tool)
    if tool is None:
        raise ValueError(f"watch.tool: there is no tool '{spec.tool}'.")
    if not getattr(tool, "in_flows", True) or not getattr(tool, "read_only", False):
        raise ValueError(f"watch.tool: '{spec.tool}' is not a read-only tool; a watch may only read "
                         "(the tool reference marks those that do).")
    if needs_approval(tool, spec.tool, dict(spec.args), None):
        raise ValueError(f"watch.tool: '{spec.tool}' needs approval with these arguments "
                         "(e.g. a request other than GET); a watch may only read.")
    return tool


def session_of(flow_id: str, trigger: FlowTrigger) -> str:
    """The probe's own work folder (a tool reading a file finds it there
    or in the knowledge folder)."""
    return f"trigger-{flow_id}-{trigger.id}"


def probe(project: ProjectContext, flow_id: str, trigger: FlowTrigger) -> Any:
    """Calls the tool (blocking: from a worker thread) and returns its data:
    a dict or list for tools that offer data, else their text."""
    spec = trigger.watch
    assert spec is not None
    tool = check_tool(trigger)
    executor = ToolExecutor([tool], context={
        "_project": project,
        "_session_id": session_of(flow_id, trigger),
        "_work_dir": project.workbench_dir,
        "_agent_id": f"trigger:{flow_id}",
        JSON_OUTPUT_KEY: True,
        # No approval function: a call that needs one is refused
    })
    result = executor.execute(spec.tool, dict(spec.args))
    if result.is_error:
        raise RuntimeError(str(result))
    data = getattr(result, "data", None)
    return data if data is not None else str(result)


def digest(value: Any) -> str:
    text = json.dumps(value, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]


def preview(value: Any) -> str:
    text = value if isinstance(value, str) else json.dumps(value, default=str, ensure_ascii=False)
    return text if len(text) <= PREVIEW_CHARS else text[:PREVIEW_CHARS] + " …"


def _key(value: Any) -> str:
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True, default=str, ensure_ascii=False)
    return text if len(text) <= MAX_KEY_CHARS else "sha256:" + digest(text)


def evaluate(trigger: FlowTrigger, data: Any) -> Look:
    """The candidates of one look (see the module doc). TemplateResolveError
    for an expression that does not fit the data."""
    spec = trigger.watch
    assert spec is not None
    look = Look(data=data, digest=digest(data))
    if spec.items:
        items = resolver.evaluate(spec.items, {"data": data}, "watch.items")
        if not isinstance(items, list):
            raise ValueError(f"watch.items: '{spec.items}' gives {type(items).__name__}, not a list.")
        scopes = [{"data": data, "item": item} for item in items]
    else:
        scopes = [{"data": data}]
    for scope in scopes:
        fires = bool(resolver.evaluate(spec.when, scope, "watch.when")) if spec.when else True
        if spec.once_per:
            key = _key(resolver.evaluate(spec.once_per, scope, "watch.once_per"))
        elif "item" in scope:
            key = _key(scope["item"])
        elif spec.when:
            key = CONDITION_KEY
        else:
            key = look.digest
        subject = scope.get("item", data)
        label = key if spec.once_per else preview(subject)[:150]
        look.candidates.append(Candidate(key=key, context=scope, fires=fires, label=label))
    return look


def run_inputs(trigger: FlowTrigger, context: dict[str, Any]) -> dict[str, Any]:
    """The trigger's inputs with their templates filled from the look
    ({{ data.x }}, {{ item.y }})."""
    return resolver.resolve_value(dict(trigger.inputs), context, "inputs")
