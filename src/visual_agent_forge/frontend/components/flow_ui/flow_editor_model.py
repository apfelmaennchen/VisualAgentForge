"""
Visual Agent Forge - Flow Editor Model
======================================
UI-free logic of the flow editor: which fields a step type has, where a
step keeps its inputs/loop target, validation against the shared FlowConfig
schema (errors mapped to the step cards) and templates for new steps/flows.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from visual_agent_forge.frontend.components.frontmatter_document import (
    FrontmatterDocument,
    FrontmatterError,
)
from visual_agent_forge.schemas.flows import FlowConfig

STEP_TYPES = ["agent", "script", "loop"]

INPUT_KEYS = ("inputs", "task_inputs", "input_mapping")
LOOP_TARGET_KEYS = ("over", "loop_over", "items")

# Per step type: (key, label, widget, options source or static options)
STEP_FIELDS: dict[str, list[tuple[str, str, str, Any]]] = {
    "agent": [
        ("agent_id", "Agent", "select", "agents"),
        ("task_id", "Task", "select", "tasks"),
    ],
    "script": [
        ("script", "Script", "select", "scripts"),
        ("execution_mode", "Mode", "select", ["auto", "python", "cli"]),
        ("timeout", "Timeout (s)", "number", None),
    ],
    "loop": [
        ("__loop_target__", "Iterate over", "text", None),
        ("item_var", "Item variable", "text", None),
        ("concurrency", "Parallel", "number", None),
        ("output_mode", "Output", "select", ["all", "last_only"]),
    ],
}

StepPath = tuple[int, ...]  # (2,) = steps[2]; (2, 0) = steps[2].steps[0]

_PY_FUNC = re.compile(r"^def\s+([A-Za-z_]\w*)\s*\(", re.MULTILINE)
_PY_BLOCK = re.compile(r"```python[^\n]*\n(.*?)```", re.DOTALL)
_SLUG = re.compile(r"[^a-z0-9_]+")


def list_path(step_path: StepPath) -> list[str | int]:
    """Document path of the list that contains the step."""
    path: list[str | int] = ["steps"]
    for index in step_path[:-1]:
        path += [index, "steps"]
    return path


def doc_path(step_path: StepPath) -> list[str | int]:
    """Document path of the step mapping itself."""
    return list_path(step_path) + [step_path[-1]]


def inputs_key(step: dict[str, Any]) -> str:
    return next((k for k in INPUT_KEYS if k in step), "inputs")


def loop_target_key(step: dict[str, Any]) -> str:
    return next((k for k in LOOP_TARGET_KEYS if k in step), "over")


def script_names(body: str) -> list[str]:
    """Function names defined in the flow's inline ```python blocks."""
    names: list[str] = []
    for block in _PY_BLOCK.findall(body or ""):
        for name in _PY_FUNC.findall(block):
            if name not in names and not name.startswith("_"):
                names.append(name)
    return names


def task_variables(task_text: str) -> list[str]:
    """input_variables declared in a task file's frontmatter."""
    try:
        doc = FrontmatterDocument(task_text)
    except FrontmatterError:
        return []
    variables = doc.get(["input_variables"]) or []
    return [str(v) for v in variables] if isinstance(variables, list) else []


def all_step_ids(doc: FrontmatterDocument) -> set[str]:
    ids: set[str] = set()

    def walk(steps: Any) -> None:
        for step in steps or []:
            if isinstance(step, dict):
                if step.get("id"):
                    ids.add(str(step["id"]))
                walk(step.get("steps"))

    walk(doc.get(["steps"]))
    return ids


def new_step(
    step_type: str, existing_ids: set[str], scripts: list[str] | None = None
) -> dict[str, Any]:
    base = {"agent": "agent_step", "script": "script_step", "loop": "loop"}[step_type]
    number = 1
    while f"{base}_{number}" in existing_ids:
        number += 1
    step_id = f"{base}_{number}"
    if step_type == "agent":
        return {"id": step_id, "type": "agent", "agent_id": "default_agent", "task_id": "", "inputs": {}}
    if step_type == "script":
        # Prefill with the first inline function, if the flow has one
        return {"id": step_id, "type": "script", "script": (scripts or ["my_script"])[0]}
    return {
        "id": step_id,
        "type": "loop",
        "over": "{{ steps.previous_step }}",
        "item_var": "item",
        "steps": [],
    }


def slugify(name: str) -> str:
    return _SLUG.sub("_", name.strip().lower()).strip("_")


def new_flow_text(name: str) -> str:
    return (
        "---\n"
        f"name: {name}\n"
        "description: \n"
        "steps:\n"
        "  - id: first_step\n"
        "    type: agent\n"
        "    agent_id: default_agent\n"
        "    task_id: websearch_task\n"
        "    inputs:\n"
        '      topic: "{{ inputs.topic }}"\n'
        "---\n\n"
        f"# {name}\n\n"
        "Describe what this flow does. Inline ```python blocks define script steps.\n"
    )


@dataclass
class ValidationReport:
    header: list[str] = field(default_factory=list)
    steps: dict[StepPath, list[str]] = field(default_factory=dict)

    @property
    def count(self) -> int:
        return len(self.header) + sum(len(v) for v in self.steps.values())


def validate_flow(
    doc: FrontmatterDocument,
    flow_ref: str,
    agents: list[str] | None = None,
    tasks: list[str] | None = None,
) -> ValidationReport:
    """Validates the document against FlowConfig and checks that referenced
    agents/tasks exist. Errors are grouped per step path."""
    report = ValidationReport()
    data = doc.to_plain()
    data.setdefault("id", flow_ref)
    data.setdefault("name", flow_ref)

    try:
        FlowConfig.model_validate(data)
    except ValidationError as exc:
        for error in exc.errors():
            step_path, field_name = _split_loc(error["loc"])
            message = error["msg"].removeprefix("Value error, ")
            text = f"{field_name}: {message}" if field_name else message
            if step_path:
                report.steps.setdefault(step_path, []).append(text)
            else:
                report.header.append(text)

    def walk(steps: Any, prefix: StepPath) -> None:
        for index, step in enumerate(steps or []):
            if not isinstance(step, dict):
                continue
            path = prefix + (index,)
            if step.get("type") == "agent":
                if agents is not None and step.get("agent_id") and step["agent_id"] not in agents:
                    report.steps.setdefault(path, []).append(
                        f"agent_id: no agent '{step['agent_id']}' in agents/"
                    )
                if tasks is not None and step.get("task_id") and step["task_id"] not in tasks:
                    report.steps.setdefault(path, []).append(
                        f"task_id: no task '{step['task_id']}' in tasks/"
                    )
            walk(step.get("steps"), path)

    walk(data.get("steps"), ())
    return report


def _split_loc(loc: tuple[Any, ...]) -> tuple[StepPath, str]:
    """('steps', 1, 'steps', 0, 'agent_id') -> ((1, 0), 'agent_id')"""
    step_path: list[int] = []
    rest = list(loc)
    while len(rest) >= 2 and rest[0] == "steps" and isinstance(rest[1], int):
        step_path.append(rest[1])
        rest = rest[2:]
    field_name = ".".join(str(part) for part in rest)
    return tuple(step_path), field_name
