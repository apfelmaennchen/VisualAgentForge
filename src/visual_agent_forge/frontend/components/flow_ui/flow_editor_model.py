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

# Mouse-over hints for the editor fields
FIELD_HINTS: dict[str, str] = {
    "flow_name": "Display name of the flow (the file name is its id).",
    "flow_description": "What the flow does; shown above the steps in run mode.",
    "session_history": "true: agent steps also get the earlier messages of the session "
    "(previous steps and previous runs in the same session). false: each agent step "
    "only sees its task prompt. Single agent steps can override this.",
    "id": "Unique id of the step. Later steps use its result as {{ steps.<id> }}.",
    "name": "Optional label shown on the card and in the run view.",
    "type": "agent: an agent works on a task · script: a Python function or CLI "
    "command · loop: runs the nested steps once per item.",
    "agent_id": "Agent from agents/ (model, tools, skills, system prompt).",
    "task_id": "Task from tasks/ (prompt template, input variables, output format). "
    "Selecting a task maps its input variables.",
    "step_session_history": "Flow default: use the flow setting · Expose: the agent "
    "also sees the session's earlier messages · Isolated: only its task prompt.",
    "script": "Inline Python function of this flow (arguments = the inputs), or a "
    "script from scripts/ / a CLI command.",
    "execution_mode": "auto: inline function, then scripts/ file, then CLI command · "
    "python: Python only · cli: run as command.",
    "timeout": "Maximum run time of the script in seconds.",
    "__loop_target__": "List to iterate over, e.g. {{ steps.<id> }} or a JSON list.",
    "item_var": "Name of the current item inside the loop, e.g. {{ topic }}.",
    "concurrency": "How many iterations run at the same time (keep it at or below "
    "OLLAMA_NUM_PARALLEL).",
    "output_mode": "all: the loop result is the list of all iteration results · "
    "last_only: only the last one.",
    "input_name": "Name the task (template variable) or function (argument) receives.",
    "input_value": "Text or template, e.g. {{ inputs.topic }} or {{ steps.search.summary }}.",
}

_PY_FUNC = re.compile(r"^def\s+([A-Za-z_]\w*)\s*\(", re.MULTILINE)
_PY_BLOCK = re.compile(r"```python[^\n]*\n(.*?)```", re.DOTALL)
_PY_BLOCK_SPAN = re.compile(r"```python([^\n]*)\n(.*?)```", re.DOTALL)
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


@dataclass
class ScriptBlock:
    """A ```python block in the flow body; start/end delimit its code."""

    index: int
    start: int
    end: int
    tag: str
    code: str

    @property
    def functions(self) -> list[str]:
        return [n for n in _PY_FUNC.findall(self.code) if not n.startswith("_")]


def script_blocks(body: str) -> list[ScriptBlock]:
    blocks = []
    for index, match in enumerate(_PY_BLOCK_SPAN.finditer(body or "")):
        blocks.append(
            ScriptBlock(
                index=index,
                start=match.start(2),
                end=match.end(2),
                tag=match.group(1).strip(),
                code=match.group(2),
            )
        )
    return blocks


def block_for_script(body: str, name: str) -> ScriptBlock | None:
    """The block that defines `name` (explicit "#name" tag or `def name(`)."""
    for block in script_blocks(body):
        if block.tag == f"#{name}" or name in block.functions:
            return block
    return None


def replace_block_code(body: str, index: int, code: str) -> str:
    blocks = script_blocks(body)
    if not 0 <= index < len(blocks):
        return body
    block = blocks[index]
    if code and not code.endswith("\n"):
        code += "\n"
    return body[: block.start] + code + body[block.end :]


def append_script(body: str, name: str, params: list[str]) -> str:
    """Appends a new inline function (in its own ```python block)."""
    signature = ", ".join(p for p in params if p.isidentifier())
    block = (
        f"```python\n"
        f"def {name}({signature}):\n"
        f"    # Arguments are the step's resolved inputs; the return value is the step result.\n"
        f"    return None\n"
        f"```\n"
    )
    separator = "" if not body or body.endswith("\n\n") else ("\n" if body.endswith("\n") else "\n\n")
    return f"{body}{separator}{block}"


def task_variables(task_text: str) -> list[str]:
    """input_variables declared in a task file's frontmatter."""
    try:
        doc = FrontmatterDocument(task_text)
    except FrontmatterError:
        return []
    variables = doc.get(["input_variables"]) or []
    return [str(v) for v in variables] if isinstance(variables, list) else []


def task_output_fields(task_text: str) -> list[str]:
    """Top-level fields of a task's structured result (output_schema of type
    object), e.g. ["summary", "sentiment"]."""
    try:
        doc = FrontmatterDocument(task_text)
    except FrontmatterError:
        return []
    properties = doc.get(["output_schema", "properties"])
    return [str(k) for k in properties] if isinstance(properties, dict) else []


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


_INPUT_REFERENCE = re.compile(r"\binputs\.(\w+)")


def available_references(
    doc: FrontmatterDocument,
    step_path: StepPath,
    output_fields: dict[str, list[str]] | None = None,
) -> list[tuple[str, str]]:
    """(label, expression) pairs a step can use in its inputs: flow inputs,
    results of earlier steps in its scope (plus the fields of their task's
    output_schema, from `output_fields`: task_id -> fields), and loop
    variables of enclosing loops. Later steps are not offered (their results
    do not exist yet)."""
    output_fields = output_fields or {}
    refs: list[tuple[str, str]] = []

    flow_inputs: list[str] = []
    for name in _INPUT_REFERENCE.findall(dump_frontmatter_values(doc)):
        if name not in flow_inputs:
            flow_inputs.append(name)
    refs += [(f"flow input: {n}", f"{{{{ inputs.{n} }}}}") for n in flow_inputs]

    steps: Any = doc.get(["steps"]) or []
    for depth, index in enumerate(step_path):
        if not isinstance(steps, list):
            break
        for earlier in steps[:index]:
            if isinstance(earlier, dict) and earlier.get("id"):
                step_id = earlier["id"]
                refs.append((f"result of {step_id}", f"{{{{ steps.{step_id} }}}}"))
                for name in output_fields.get(str(earlier.get("task_id") or ""), []):
                    refs.append((f"{step_id} → {name}", f"{{{{ steps.{step_id}.{name} }}}}"))
        current = steps[index] if index < len(steps) else None
        if depth < len(step_path) - 1 and isinstance(current, dict):
            item_var = str(current.get("item_var") or "item")
            refs += [
                (f"loop item ({current.get('id')})", f"{{{{ {item_var} }}}}"),
                ("loop index (1-based)", "{{ loop.index }}"),
            ]
            steps = current.get("steps") or []
    return refs


def dump_frontmatter_values(doc: FrontmatterDocument) -> str:
    """All string values of the frontmatter joined, for reference scanning."""
    values: list[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
        elif isinstance(node, str):
            values.append(node)

    walk(doc.to_plain())
    return "\n".join(values)


def slugify(name: str) -> str:
    return _SLUG.sub("_", name.strip().lower()).strip("_")


def new_flow_text(name: str) -> str:
    return (
        "---\n"
        f"name: {name}\n"
        "description: \n"
        "session_history: false\n"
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
