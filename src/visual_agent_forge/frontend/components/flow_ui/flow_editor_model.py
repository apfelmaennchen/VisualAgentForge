"""
Visual Agent Forge - Flow Editor Model
======================================
UI-free logic of the flow editor: which fields a step type has, where a
step keeps its inputs/loop target, validation against the shared FlowConfig
schema (errors mapped to the step cards) and templates for new steps/flows.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

import yaml
from pydantic import ValidationError

from visual_agent_forge.frontend.components.frontmatter_document import (
    FrontmatterDocument,
    FrontmatterError,
)
from visual_agent_forge.schemas.flows import FlowConfig

STEP_TYPES = ["agent", "tool", "script", "flow", "loop", "condition", "decision", "hitl"]
DECISION_TYPES = ["choice", "yes_no", "score"]
# What a decision answer holds, per question type (see decision_handler)
DECISION_FIELDS = {"choice": ["choice", "probability", "confidence"], "yes_no": ["yes", "probability", "confidence"],
                   "score": ["score", "level", "confidence"]}

# Container steps and the keys of their nested step lists. Loop bodies are
# addressed without marker ((2, 0) = steps[2].steps[0]), branches with one
# ((2, "then", 0) = steps[2].then[0]); the backend check uses the same paths.
BRANCHES = ("then", "else")
FORM_FIELD_TYPES = ["text", "textarea", "number", "bool", "choice", "list", "file"]
# Only review (hitl) forms: one send button per option
HITL_FIELD_TYPES = [*FORM_FIELD_TYPES, "buttons", "checklist"]

INPUT_KEYS = ("inputs", "task_inputs", "input_mapping")
LOOP_TARGET_KEYS = ("over", "loop_over", "items")

# Per step type: (key, label, widget, options source or static options)
STEP_FIELDS: dict[str, list[tuple[str, str, str, Any]]] = {
    "agent": [
        ("agent_id", "Agent", "select", "agents"),
        ("task_id", "Task", "select", "tasks"),
    ],
    "tool": [
        ("tool", "Tool", "select", "tools"),
        ("approve", "Approve", "bool", None),
    ],
    "script": [
        ("script", "Script", "select", "scripts"),
        ("execution_mode", "Mode", "select", ["auto", "python", "cli"]),
        ("timeout", "Timeout (s)", "number", None),
    ],
    "flow": [
        ("flow_ref", "Flow", "select", "flows"),
    ],
    "loop": [
        ("__loop_target__", "Iterate over", "text", None),
        ("item_var", "Item variable", "text", None),
        ("concurrency", "Parallel", "number", None),
        ("output_mode", "Output", "select", ["all", "last_only"]),
        ("on_error", "On error", "select", ["fail", "continue", "collect"]),
        ("flow_ref", "Flow per item", "select", "flows"),
    ],
    "condition": [
        ("condition", "Condition", "text", None),
    ],
    "decision": [
        ("state", "What is decided about", "text", None),
        ("model", "Model (empty: VAF_DECISION_MODEL)", "text", None),
    ],
    "hitl": [
        ("message", "Message to the reviewer", "text", None),
        ("show", "Show for review", "text", None),
    ],
}

# (2,) = steps[2]; (2, 0) = steps[2].steps[0]; (2, "then", 0) = steps[2].then[0]
StepPath = tuple[int | str, ...]

# Mouse-over hints for the editor fields
# Shown in the select list itself: a tooltip does not show while the list
# is open, the moment one chooses. Each starts with "<value>:", the part
# the field shows once chosen
OPTION_LABELS: dict[str, dict[str, str]] = {
    "on_error": {
        "fail": "fail: one failure stops the run",
        "continue": "continue: leave failures out",
        "collect": "collect: keep failures as entries (outside data, a model per item)",
    },
    "output_mode": {
        "all": "all: every iteration's result",
        "last_only": "last_only: the last result only",
    },
}


def labelled_options(key: str, options: list[str]) -> list[str] | dict[str, str]:
    """The options of a select, with their description where there is one."""
    labels = OPTION_LABELS.get(key)
    return {o: labels.get(o, o) for o in options} if labels else options


FIELD_HINTS: dict[str, str] = {
    "flow_name": "Display name of the flow (the file name is its id).",
    "flow_description": "What the flow does; shown above the steps in run mode.",
    "flow_output": "What the run's result is (shown in the inspector when a run finishes): "
    "a top-level step id, e.g. 'summarize', or an expression like {{ steps.report.text }}. "
    "Empty: the last step with a result (review steps do not count).",
    "flow_inputs": "What a run asks for: the start form in run mode, and what the CLI's "
    "--input accepts. Values are checked (type, required) when a run starts; steps use "
    "them as {{ inputs.<name> }}.",
    "declare_inputs": "Declares every {{ inputs.<name> }} the steps use but the flow "
    "does not declare yet (a loop's 'over' becomes a list input).",
    "input_default": "Used when the start form leaves the field empty.",
    "session_history": "true: agent steps also get the earlier messages of the session "
    "(previous steps and previous runs in the same session). false: each agent step "
    "only sees its task prompt. Single agent steps can override this.",
    "id": "Unique id of the step. Later steps use its result as {{ steps.<id> }}.",
    "name": "Optional label shown on the card and in the run view.",
    "type": "agent: an agent works on a task · tool: one tool call without a model "
    "(the inputs are its arguments) · script: a Python function or CLI "
    "command · flow: runs another flow of the project as one step · loop: runs "
    "the nested steps once per item · condition: runs the "
    "'then' or 'else' steps · hitl: waits for a person to review and answer.",
    "agent_id": "Agent from agents/ (model, tools, skills, system prompt).",
    "task_id": "Task from tasks/ (prompt template, input variables, output format). "
    "Selecting a task maps its input variables.",
    "step_session_history": "Flow default: use the flow setting · Expose: the agent "
    "also sees the session's earlier messages · Isolated: only its task prompt.",
    "tool": "A tool of VAF (the same the agents use): called once, without a model; the "
    "inputs are its arguments. Its result is the tool's value: data if the tool returns "
    "data, otherwise its text. Try a tool with an agent in the chat first.",
    "approve": "Tools that need a person's approval (sending or deleting mail, API calls "
    "other than GET) run in a flow only when this is set: the call is written in the flow. "
    "Put a review step before it, so a person sees what will happen.",
    "script": "Inline Python function of this flow (arguments = the inputs), or a "
    "script from scripts/ / a CLI command.",
    "execution_mode": "auto: inline function, then scripts/ file, then CLI command · "
    "python: Python only · cli: run as command.",
    "timeout": "Maximum run time of the script in seconds.",
    "__loop_target__": "List to iterate over, e.g. {{ steps.<id> }} or a JSON list.",
    "item_var": "Name of the current item inside the loop, e.g. {{ topic }}.",
    "concurrency": "How many iterations run at the same time (keep it at or below "
    "OLLAMA_NUM_PARALLEL).",
    "flow_ref": "Flow of the project to run as one step. Its declared inputs are "
    "mapped below; its output (or last result) is the step result. In a loop: runs "
    "the flow once per item instead of nested steps (the item is passed as the "
    "input named like the item variable).",
    "on_error": "fail: a failed iteration fails the loop · continue: skip it, the "
    "result lists only the successful iterations · collect: keep going and put "
    "{error, failed_step, item} in place of the failed iteration's result.",
    "output_mode": "all: the loop result is the list of all iteration results · "
    "last_only: only the last one.",
    "condition": "Expression on earlier results, e.g. steps.classify.category == 'invoice' "
    "or steps.review.decision == 'approve'. A typo fails the step instead of counting as false.",
    "message": "What the reviewer is asked; templates allowed, e.g. "
    "Please check the offer for {{ inputs.customer }}.",
    "show": "What the reviewer should look at, e.g. {{ steps.draft }}.",
    "state": "What the questions are about: text or a result, e.g. {{ inputs.body }} or {{ steps.mail }}.",
    "model": "A System One model of Ollama (v0.35 or later), e.g. nimble. Empty: VAF_DECISION_MODEL.",
    "questions": "Questions answered with probabilities, in one call (no text is generated). "
    "choice: one of 2-26 options · yes_no: the probability of yes · score: a place on a scale of 2-26 levels. "
    "A condition after it routes on the answer and can ask how sure it is, e.g. "
    "steps.triage.team.choice == 'billing' and steps.triage.team.confidence > 0.7.",
    "criteria": "choice: one option per line, 'key: description' (or just the key) · score: one level per "
    "line, lowest first · yes_no: optional 'yes: …' and 'no: …' lines.",
    "form": "Fields the reviewer fills in. The step result is a dict of their values, "
    "e.g. {{ steps.<id>.decision }}. Without fields the reviewer just continues.",
    "form_default": "Pre-filled value, e.g. {{ steps.draft }} to let the reviewer edit a draft.",
    "checklist_items": "The rows to tick, e.g. {{ steps.rows }}: texts, or records with value (the "
                       "answer when ticked) and label (shown, Markdown). Default: the values ticked at first.",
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
    parts = list(step_path[:-1])
    position = 0
    while position < len(parts):
        path.append(parts[position])
        position += 1
        if position < len(parts) and isinstance(parts[position], str):
            path.append(parts[position])  # branch marker
            position += 1
        else:
            path.append("steps")
    return path


def nested_lists(step: dict[str, Any]) -> list[tuple[str | None, Any]]:
    """(marker, steps) of a container step: [(None, body)] for loops,
    [("then", ...), ("else", ...)] for conditions, [] otherwise."""
    if step.get("type") == "condition":
        return [(marker, step.get(marker)) for marker in BRANCHES]
    # A loop running a flow per item has no 'steps:' yet, but steps can be added
    if "steps" in step or step.get("type") == "loop":
        return [(None, step.get("steps"))]
    return []


def child_path(parent: StepPath, marker: str | None) -> StepPath:
    """Prefix for the steps inside a container (loop body or branch)."""
    return parent + ((marker,) if marker else ())


def step_number(path: StepPath) -> str:
    """Display number, e.g. "3.then.1"."""
    return ".".join(str(p + 1) if isinstance(p, int) else p for p in path)


def doc_path(step_path: StepPath) -> list[str | int]:
    """Document path of the step mapping itself."""
    return list_path(step_path) + [step_path[-1]]


def input_text(value: Any) -> str:
    """An input's value in its field: a list or mapping as JSON
    (["a@b.de"]), not Python's ['a@b.de'] (written back, that is text)."""
    if value is None:
        return ""
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False, default=str)
    return str(value)


def input_value(text: str) -> Any:
    """What an input's field holds, for the file: a list or mapping written
    in brackets (["a@b.de"], ['a@b.de'], {"k": 1}) is one, everything else
    stays text (also "{{ steps.x }}" and a text with brackets in it)."""
    stripped = (text or "").strip()
    if not (stripped.startswith("[") and stripped.endswith("]")) and not (
            stripped.startswith("{") and stripped.endswith("}") and not stripped.startswith(("{{", "{%"))):
        return text
    try:
        value = yaml.safe_load(stripped)
    except yaml.YAMLError:
        return text
    return value if isinstance(value, (list, dict)) else text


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
                for _, nested in nested_lists(step):
                    walk(nested)

    walk(doc.get(["steps"]))
    return ids


def new_step(
    step_type: str,
    existing_ids: set[str],
    scripts: list[str] | None = None,
    previous_id: str | None = None,
) -> dict[str, Any]:
    """Template for a new step; `previous_id` (the step before it) is used
    where a new step typically refers to the previous result."""
    base = {
        "agent": "agent_step", "tool": "tool_step", "script": "script_step", "flow": "sub_flow", "loop": "loop",
        "condition": "check", "hitl": "review", "decision": "decide",
    }[step_type]
    previous = previous_id or "previous_step"
    number = 1
    while f"{base}_{number}" in existing_ids:
        number += 1
    step_id = f"{base}_{number}"
    if step_type == "agent":
        return {"id": step_id, "type": "agent", "agent_id": "vaf_default", "task_id": "", "inputs": {}}
    if step_type == "tool":
        return {"id": step_id, "type": "tool", "tool": "", "inputs": {}}
    if step_type == "script":
        # Prefill with the first inline function, if the flow has one
        return {"id": step_id, "type": "script", "script": (scripts or ["my_script"])[0]}
    if step_type == "flow":
        return {"id": step_id, "type": "flow", "flow_ref": "", "inputs": {}}
    if step_type == "condition":
        return {
            "id": step_id,
            "type": "condition",
            "condition": f"steps.{previous} == 'yes'",
            "then": [],
            "else": [],
        }
    if step_type == "decision":
        return {
            "id": step_id,
            "type": "decision",
            "state": f"{{{{ steps.{previous} }}}}",
            "questions": {"answer": {"type": "choice", "instructions": "Which fits best?",
                                     "criteria": {"first": "The first option", "second": "The second option"}}},
        }
    if step_type == "hitl":
        return {
            "id": step_id,
            "type": "hitl",
            "message": "Please review the result.",
            "show": f"{{{{ steps.{previous} }}}}",
            "form": [{"name": "decision", "type": "choice", "options": ["approve", "reject"]}],
        }
    return {
        "id": step_id,
        "type": "loop",
        "over": f"{{{{ steps.{previous} }}}}",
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
    parts = list(step_path)
    position = 0
    while position < len(parts) and isinstance(steps, list):
        index = parts[position]
        if not isinstance(index, int):
            break
        for earlier in steps[:index]:
            if isinstance(earlier, dict) and earlier.get("id"):
                step_id = earlier["id"]
                refs.append((f"result of {step_id}", f"{{{{ steps.{step_id} }}}}"))
                for name in _result_fields(earlier, output_fields):
                    refs.append((f"{step_id} → {name}", f"{{{{ steps.{step_id}.{name} }}}}"))
        current = steps[index] if index < len(steps) else None
        position += 1
        if position >= len(parts) or not isinstance(current, dict):
            break
        if isinstance(parts[position], str):
            # Inside a branch: same variables, the branch's own steps
            steps = current.get(parts[position]) or []
            position += 1
        else:
            item_var = str(current.get("item_var") or "item")
            refs += [
                (f"loop item ({current.get('id')})", f"{{{{ {item_var} }}}}"),
                ("loop index (1-based)", "{{ loop.index }}"),
            ]
            steps = current.get("steps") or []
    return refs


def result_fields(step: dict[str, Any], output_fields: dict[str, list[str]]) -> list[str]:
    """Known fields of a step's result (see _result_fields)."""
    return _result_fields(step, output_fields)


def _result_fields(step: dict[str, Any], output_fields: dict[str, list[str]]) -> list[str]:
    """Known fields of a step's result: task output_schema, HITL form, or
    the answers of a decision (team.choice, team.confidence)."""
    if step.get("type") == "decision":
        questions = step.get("questions") or {}
        return [f"{name}.{field}" for name, question in questions.items() if isinstance(question, dict)
                for field in DECISION_FIELDS.get(str(question.get("type")), [])]
    if step.get("type") == "hitl":
        form = step.get("form") or []
        return [str(f["name"]) for f in form if isinstance(f, dict) and f.get("name")]
    return output_fields.get(str(step.get("task_id") or ""), [])


def criteria_text(question_type: str, criteria: Any) -> str:
    """A decision question's criteria as the editor shows them: one per line."""
    if isinstance(criteria, dict):
        return "\n".join(f"{key}: {value}" if value else str(key) for key, value in criteria.items())
    if isinstance(criteria, list):
        return "\n".join(str(item) for item in criteria)
    return ""


def parse_criteria(question_type: str, text: str) -> Any:
    """The editor's lines back into criteria: {key: description} for choice
    and yes_no, a list for score; None when empty."""
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    if not lines:
        return None
    if question_type == "score":
        return lines
    criteria: dict[str, str | None] = {}
    for line in lines:
        key, _, description = line.partition(":")
        criteria[key.strip()] = description.strip() or None
    return criteria


def new_question(question_type: str) -> dict[str, Any]:
    if question_type == "choice":
        return {"type": "choice", "instructions": "Which fits best?",
                "criteria": {"first": "The first option", "second": "The second option"}}
    if question_type == "score":
        return {"type": "score", "instructions": "How much?", "criteria": ["low", "medium", "high"]}
    return {"type": "yes_no", "instructions": "Is it so?"}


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
    """A new flow without steps: they come from the editor's library (an
    example step would name a task the project may not have, and start the
    flow with an error)."""
    return (
        "---\n"
        f"name: {name}\n"
        "description: \n"
        "session_history: false\n"
        "steps: []\n"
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
            for marker, nested in nested_lists(step):
                walk(nested, child_path(path, marker))

    walk(data.get("steps"), ())
    return report


def _split_loc(loc: tuple[Any, ...]) -> tuple[StepPath, str]:
    """('steps', 1, 'steps', 0, 'agent_id') -> ((1, 0), 'agent_id');
    ('steps', 1, 'then', 0, 'agent_id') -> ((1, 'then', 0), 'agent_id')"""
    step_path: list[int | str] = []
    rest = list(loc)
    markers = {"then": "then", "then_steps": "then", "else": "else", "else_steps": "else"}
    while len(rest) >= 2 and isinstance(rest[1], int) and (
        (rest[0] == "steps") or (rest[0] in markers and step_path)
    ):
        if rest[0] in markers:
            step_path.append(markers[rest[0]])
        step_path.append(rest[1])
        rest = rest[2:]
    field_name = ".".join(str(part) for part in rest)
    return tuple(step_path), field_name


_INPUT_REF = re.compile(r"\b(?:inputs|initial_inputs)\.(\w+)")


def undeclared_input_refs(steps: Any, declared: Any) -> list[tuple[str, str]]:
    """(name, type) for every inputs.<name> the steps reference but the flow
    does not declare, in order of appearance. An input a loop iterates over
    ('over'/'loop_over') is declared as a list."""
    known = {str(f.get("name")) for f in declared or [] if isinstance(f, dict)}
    found: dict[str, str] = {}

    def scan(value: Any, kind: str) -> None:
        if isinstance(value, dict):
            for item in value.values():
                scan(item, kind)
        elif isinstance(value, list):
            for item in value:
                scan(item, kind)
        elif isinstance(value, str):
            for name in _INPUT_REF.findall(value):
                if name not in known and (name not in found or kind == "list"):
                    found[name] = kind

    def walk(step_list: Any) -> None:
        for step in step_list if isinstance(step_list, list) else []:
            if not isinstance(step, dict):
                continue
            for key, value in step.items():
                if key in ("steps", "then", "else"):
                    walk(value)
                else:
                    scan(value, "list" if key in ("over", "loop_over", "items") else "text")

    walk(steps)
    return list(found.items())
