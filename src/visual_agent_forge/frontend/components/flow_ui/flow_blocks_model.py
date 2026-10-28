"""
Visual Agent Forge - Block Editor Model
=======================================
What the block editor shows, without NiceGUI (tested on its own):

- each step as a sentence ("Ask zeugnis_pruefer to do zeugnis_satz_bewerten",
  "Repeat with each satz in …"), its fields as slots in the sentence;
- references in a value as pills with a readable name instead of
  {{ steps.zuordnung.saetze }}: "Zuordnung › saetze";
- the action library: control steps, the project's tasks and the tools a
  flow may call, grouped and searchable.

The flow file stays the truth: the editor changes the same document as
the card editor and the file view, only the presentation differs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# One colour per step type, as on a Shortcuts action (Tailwind colour names)
TYPE_COLOR = {
    "agent": "violet", "tool": "sky", "script": "slate", "flow": "teal",
    "loop": "amber", "condition": "orange", "decision": "pink", "hitl": "emerald",
}

# A step as a sentence; {key} is a slot for the step's field
SENTENCES = {
    "agent": "Ask {agent_id} to do {task_id}",
    "tool": "Use {tool}",
    "script": "Run the script {script}",
    "flow": "Run the flow {flow_ref}",
    "loop": "Repeat with each {item_var} in {__loop_target__}",
    "condition": "If {condition}",
    "decision": "Decide about {state}",
    "hitl": "Ask a person: {message}",
}
# Where a container step's nested list ends, and what its 'else' is called
END_LABEL = {"loop": "End of repeat", "condition": "End if"}
BRANCH_LABEL = {"then": None, "else": "Otherwise"}

_SLOT = re.compile(r"\{(\w+)\}")
_TEMPLATE = re.compile(r"\{\{\s*(.*?)\s*\}\}", re.DOTALL)
_PATH = r"(?:\.[A-Za-z_]\w*|\[\d+\])*"


def sentence_parts(step_type: str) -> list[tuple[str, str]]:
    """("text", words) and ("slot", field key) in reading order."""
    template = SENTENCES.get(step_type, step_type or "Step")
    parts: list[tuple[str, str]] = []
    position = 0
    for match in _SLOT.finditer(template):
        if match.start() > position:
            parts.append(("text", template[position:match.start()]))
        parts.append(("slot", match.group(1)))
        position = match.end()
    if position < len(template):
        parts.append(("text", template[position:]))
    return parts


# --- references as pills ------------------------------------------------------------


@dataclass
class Segment:
    """A piece of a value: plain text, or a reference shown as a pill."""

    kind: str  # "text" | "ref"
    text: str  # as written in the file
    label: str = ""  # what the pill says


@dataclass
class Scope:
    """What a step can refer to: step ids with their display names, loop
    item variables, the flow's inputs."""

    step_names: dict[str, str] = field(default_factory=dict)
    item_vars: list[str] = field(default_factory=list)


def _readable(path: str) -> str:
    """'.saetze[0].text' -> 'saetze › 0 › text'."""
    parts = re.findall(r"[A-Za-z_]\w*|\d+", path)
    return " › ".join(parts)


def reference_label(expression: str, scope: Scope) -> str | None:
    """A readable name for a simple reference, None for anything else (a
    filter, arithmetic, a literal): those stay as they are written."""
    expression = expression.strip()
    match = re.fullmatch(rf"inputs\.(\w+)({_PATH})", expression)
    if match:
        rest = _readable(match.group(2))
        return f"Input · {match.group(1)}" + (f" › {rest}" if rest else "")
    match = re.fullmatch(rf"steps\.(\w+)({_PATH})", expression)
    if match:
        name = scope.step_names.get(match.group(1), match.group(1))
        rest = _readable(match.group(2))
        return name + (f" › {rest}" if rest else "")
    if expression in ("loop.index", "loop.index0"):
        return "Repeat index"
    match = re.fullmatch(rf"(\w+)({_PATH})", expression)
    if match and match.group(1) in scope.item_vars:
        rest = _readable(match.group(2))
        return f"Each {match.group(1)}" + (f" › {rest}" if rest else "")
    return None


def segments(value: Any, scope: Scope, bare: bool = False) -> list[Segment]:
    """A field's value as text and pills. `bare`: an expression without
    {{ }} (a condition), where references stand in the code itself."""
    text = "" if value is None else str(value)
    if bare:
        names = "|".join(re.escape(v) for v in ["steps", "inputs", *scope.item_vars])
        pattern = re.compile(rf"\b(?:(?:{names}){_PATH}|loop\.index0?)\b")
        result: list[Segment] = []
        position = 0
        for match in pattern.finditer(text):
            label = reference_label(match.group(0), scope)
            if label is None or match.group(0) in ("steps", "inputs"):
                continue
            if match.start() > position:
                result.append(Segment("text", text[position:match.start()]))
            result.append(Segment("ref", match.group(0), label))
            position = match.end()
        if position < len(text):
            result.append(Segment("text", text[position:]))
        return result
    result = []
    position = 0
    for match in _TEMPLATE.finditer(text):
        if match.start() > position:
            result.append(Segment("text", text[position:match.start()]))
        label = reference_label(match.group(1), scope)
        # A template the pill cannot name is shown as code
        result.append(Segment("ref", match.group(0), label or match.group(1)))
        position = match.end()
    if position < len(text):
        result.append(Segment("text", text[position:]))
    return result


def scope_for(doc_steps: Any, step_path: tuple[int | str, ...]) -> Scope:
    """Display names of all steps (a reference may point anywhere; the
    check reports wrong ones) and the item variables around the step."""
    scope = Scope()

    def walk(steps: Any) -> None:
        for step in steps or []:
            if isinstance(step, dict) and step.get("id"):
                scope.step_names[str(step["id"])] = str(step.get("name") or step["id"])
                for key in ("steps", "then", "else"):
                    walk(step.get(key))

    walk(doc_steps)
    # Down the path: (2, 0) is inside the loop steps[2], (2, "then", 0) in a branch
    steps: Any = doc_steps
    position = 0
    while position < len(step_path) and isinstance(steps, list):
        index = step_path[position]
        if not isinstance(index, int) or index >= len(steps) or not isinstance(steps[index], dict):
            break
        current, position = steps[index], position + 1
        if position >= len(step_path):
            break
        if isinstance(step_path[position], str):
            steps, position = current.get(step_path[position]), position + 1
        else:
            if current.get("type") == "loop":
                scope.item_vars.append(str(current.get("item_var") or "item"))
            steps = current.get("steps")
    return scope


# --- the action library -------------------------------------------------------------


@dataclass
class Action:
    label: str
    description: str
    step_type: str
    group: str
    icon: str = ""
    preset: dict[str, Any] = field(default_factory=dict)  # fields set after insert (tool, task_id)


CONTROL = [
    Action("Ask an agent", "An agent works on a task (prompt template, model, tools)", "agent", "Steps"),
    Action("Use a tool", "One tool call without a model: its arguments are the inputs", "tool", "Steps"),
    Action("If", "Runs some steps when a condition holds, others otherwise", "condition", "Steps"),
    Action("Repeat with each", "Runs the steps inside once per item of a list", "loop", "Steps"),
    Action("Ask a person", "Waits until a person reviews and answers (a form, buttons)", "hitl", "Steps"),
    Action("Decide", "Answers questions with probabilities, without text (a decision model)", "decision", "Steps"),
    Action("Run a script", "A Python function of this flow, or a command", "script", "Steps"),
    Action("Run another flow", "Another flow of the project as one step", "flow", "Steps"),
]


def library(tools: dict[str, Any], tasks: list[str], query: str = "") -> list[tuple[str, list[Action]]]:
    """The actions by group, filtered by `query` (words in name or
    description). Tools that only help a model are left out."""
    actions = list(CONTROL)
    actions += [Action(task, "Task: ask an agent to do it", "agent", "Tasks", preset={"task_id": task})
                for task in tasks]
    for name in sorted(tools):
        info = tools[name]
        if not getattr(info, "in_flows", True):
            continue
        group = f"Tools · {getattr(info, 'category_label', '') or 'Other'}"
        actions.append(Action(name, getattr(info, "summary", ""), "tool", group, preset={"tool": name}))
    words = query.lower().split()
    if words:
        actions = [a for a in actions if all(w in f"{a.label} {a.description} {a.group}".lower() for w in words)]
    groups: dict[str, list[Action]] = {}
    for action in actions:
        groups.setdefault(action.group, []).append(action)
    return list(groups.items())
