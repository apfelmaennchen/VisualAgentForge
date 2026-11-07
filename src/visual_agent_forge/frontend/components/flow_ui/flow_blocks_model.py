"""
Visual Agent Forge - Block Editor Model
=======================================
What the block editor shows, without NiceGUI (tested on its own):

- each step as a block with a title ("Ask an agent", "Repeat with each")
  and its settings as labelled rows, as in Automator;
- references in a value as pills with a readable name instead of
  {{ steps.zuordnung.saetze }}: "Zuordnung › saetze";
- the action library: the steps and the tools a flow may call, grouped
  and searchable (a task is chosen with its agent);
- what a new step gets as its inputs: the previous step's result (or the
  loop's item), fields of the same name, else a flow input.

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

# A block's title, and its main settings as rows (label, field key)
TITLES = {
    "agent": "Ask an agent", "tool": "Use a tool", "script": "Run a script", "flow": "Run a flow",
    "loop": "Repeat with each", "condition": "If", "decision": "Decide", "hitl": "Ask a person",
}
SLOTS = {
    "agent": [("Agent", "agent_id"), ("Task", "task_id")],
    "tool": [("Tool", "tool")],
    "script": [("Script", "script")],
    "flow": [("Flow", "flow_ref")],
    "loop": [("Each item as", "item_var")],
    "condition": [("Condition", "condition")],
    "decision": [],
    "hitl": [("Message", "message")],
}
# What goes into a step besides its inputs: (shown as, field key), in the IN column
IN_SLOTS = {
    "loop": [("list", "__loop_target__")],
    "decision": [("about", "state")],
    "hitl": [("shows", "show")],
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
# Both branches of an If marked the same way, in its colour
BRANCH_LABEL = {"then": "Then", "else": "Else"}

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
    # Without "Input ·" or "Each": the pill's colour says where it comes from
    match = re.fullmatch(rf"inputs\.(\w+)({_PATH})", expression)
    if match:
        rest = _readable(match.group(2))
        return match.group(1) + (f" › {rest}" if rest else "")
    match = re.fullmatch(rf"steps\.(\w+)({_PATH})", expression)
    if match:
        name = scope.step_names.get(match.group(1), match.group(1))
        rest = _readable(match.group(2))
        return name + (f" › {rest}" if rest else "")
    if expression in ("loop.index", "loop.index0"):
        return "repeat no."
    match = re.fullmatch(rf"(\w+)({_PATH})", expression)
    if match and match.group(1) in scope.item_vars:
        rest = _readable(match.group(2))
        return match.group(1) + (f" › {rest}" if rest else "")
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
    Action("If", "Runs some steps when a condition holds, others otherwise", "condition", "Steps"),
    Action("Repeat with each", "Runs the steps inside once per item of a list", "loop", "Steps"),
    Action("Ask a person", "Waits until a person reviews and answers (a form, buttons)", "hitl", "Steps"),
    Action("Decide", "Answers questions with probabilities, without text (a decision model)", "decision", "Steps"),
    Action("Run a script", "A Python function of this flow, or a command", "script", "Steps"),
    Action("Run another flow", "Another flow of the project as one step", "flow", "Steps"),
]


def tool_groups(tools: dict[str, Any], query: str = "") -> list[tuple[str, list[tuple[str, str]]]]:
    """The tools a flow may call, by area in the reference's order (Mail,
    Spreadsheets, Documents …), each with its one-line summary; `query`
    words must all be in the name, summary or area."""
    from visual_agent_forge.schemas.tools import ToolCategory

    order = {category.value: number for number, category in enumerate(ToolCategory)}

    def area(info: Any) -> tuple[int, str]:
        category = getattr(info, "category", None)
        value = getattr(category, "value", category)
        return order.get(value, len(order)), getattr(info, "category_label", "") or "Other"

    words = query.lower().split()
    groups: dict[str, list[tuple[str, str]]] = {}
    for name in sorted(tools, key=lambda n: (area(tools[n])[0], n)):
        info = tools[name]
        if not getattr(info, "in_flows", True):
            continue
        label, summary = area(info)[1], getattr(info, "summary", "")
        if all(w in f"{name} {summary} {label}".lower() for w in words):
            groups.setdefault(label, []).append((name, summary))
    return list(groups.items())


# Group names of tool areas start with it; the view shows "Tools" once
TOOLS_PREFIX = "Tools · "


def library(tools: dict[str, Any], query: str = "") -> list[tuple[str, list[Action]]]:
    """The actions by group, filtered by `query` (words in name or
    description): the steps, and the tools a flow may call by area (they
    are given by VAF). A task is not an action of its own: it is what an
    agent does, chosen with the agent."""
    actions = list(CONTROL)
    for label, entries in tool_groups(tools):
        actions += [Action(name, summary, "tool", f"{TOOLS_PREFIX}{label}", preset={"tool": name})
                    for name, summary in entries]
    words = query.lower().split()
    if words:
        actions = [a for a in actions if all(w in f"{a.label} {a.description} {a.group}".lower() for w in words)]
    groups: dict[str, list[Action]] = {}
    for action in actions:
        groups.setdefault(action.group, []).append(action)
    return list(groups.items())


# --- prefilled inputs ---------------------------------------------------------------


def prefill(names: list[str], source: str | None, source_fields: list[str],
            declared: list[str]) -> dict[str, str]:
    """What a new step's inputs refer to, as in Automator where an action
    takes the previous one's result: a declared flow input of the same
    name, a field of the source with that name, then the source itself for
    the first one left (the previous step's result, or the loop's item);
    the rest become flow inputs (declared by the editor)."""
    mapping: dict[str, str] = {}
    source_used = False
    for name in names:
        if name in declared:
            mapping[name] = f"{{{{ inputs.{name} }}}}"
        elif source and name in source_fields:
            mapping[name] = f"{{{{ {source}.{name} }}}}"
        elif source and not source_used:
            mapping[name] = f"{{{{ {source} }}}}"
            source_used = True
        else:
            mapping[name] = f"{{{{ inputs.{name} }}}}"
    return mapping


def source_of(doc_steps: Any, step_path: tuple[int | str, ...]) -> str | None:
    """What a step at `step_path` naturally works on: the step before it in
    its list, else the item of the loop it is in, else (first in a branch)
    what the branch's condition step itself would work on."""
    if not step_path:
        return None
    index = step_path[-1]
    siblings = _list_at(doc_steps, step_path[:-1])
    if isinstance(index, int) and isinstance(siblings, list) and 0 < index <= len(siblings):
        previous = siblings[index - 1]
        if isinstance(previous, dict) and previous.get("id"):
            return f"steps.{previous['id']}"
    parent = step_path[:-1]
    if parent and isinstance(parent[-1], str):  # first in a branch: like the condition
        return source_of(doc_steps, parent[:-1])
    if parent:
        container = _step_at(doc_steps, parent)
        if isinstance(container, dict) and container.get("type") == "loop":
            return str(container.get("item_var") or "item")
    return None


def _step_at(doc_steps: Any, path: tuple[int | str, ...]) -> Any:
    steps: Any = doc_steps
    current: Any = None
    position = 0
    while position < len(path):
        part = path[position]
        if isinstance(part, str):
            steps = current.get(part) if isinstance(current, dict) else None
            position += 1
            continue
        if not isinstance(steps, list) or part >= len(steps):
            return None
        current = steps[part]
        position += 1
        if position < len(path) and isinstance(path[position], int):
            steps = current.get("steps") if isinstance(current, dict) else None
    return current


def _list_at(doc_steps: Any, parent: tuple[int | str, ...]) -> Any:
    """The step list a step with this parent path sits in."""
    if not parent:
        return doc_steps
    if isinstance(parent[-1], str):
        container = _step_at(doc_steps, parent[:-1])
        return container.get(parent[-1]) if isinstance(container, dict) else None
    container = _step_at(doc_steps, parent)
    return container.get("steps") if isinstance(container, dict) else None


# Where a step takes a whole result: its inputs and what a repeat, a
# decision and a review work on (a condition's code is left alone)
INPUT_MAPPING_KEYS = ("inputs", "task_inputs", "input_mapping")
_SOURCE_KEYS = ("over", "loop_over", "items", "state", "show")
# Steps whose result is the content worked on, passed on to the next block;
# a review's answer, a branch or a decision's probabilities are not
PASSES_ON = ("agent", "tool", "script", "flow", "loop")


def rewire(step: dict[str, Any], old_source: str, new_source: str) -> list[tuple[list[str], str]]:
    """(key path inside the step, new value) for every place the step takes
    `old_source` whole ({{ steps.a }}), now to take `new_source`: a block
    inserted before it passes its result on, as in Automator. A field of
    the old source ({{ steps.a.parts }}) stays: the new step rarely has it."""
    def whole(value: Any) -> bool:
        match = _TEMPLATE.fullmatch(str(value).strip()) if isinstance(value, str) else None
        return bool(match) and match.group(1).strip() == old_source

    changes: list[tuple[list[str], str]] = []
    for key in INPUT_MAPPING_KEYS:
        mapping = step.get(key)
        if isinstance(mapping, dict):
            changes += [([key, name], f"{{{{ {new_source} }}}}") for name, value in mapping.items() if whole(value)]
    changes += [([key], f"{{{{ {new_source} }}}}") for key in _SOURCE_KEYS if whole(step.get(key))]
    return changes



def script_params(body: str, name: str) -> list[str]:
    """The arguments of the flow's inline function `name` that have no
    default: what a script step must give it. [] for a function the flow
    does not define (a scripts/ file or a command)."""
    import ast

    from visual_agent_forge.frontend.components.flow_ui.flow_editor_model import block_for_script

    block = block_for_script(body, name)
    if block is None:
        return []
    try:
        tree = ast.parse(block.code)
    except SyntaxError:
        return []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            args = [a.arg for a in [*node.args.posonlyargs, *node.args.args]]
            required = args[: len(args) - len(node.args.defaults)]
            required += [a.arg for a, d in zip(node.args.kwonlyargs, node.args.kw_defaults) if d is None]
            return required
    return []


# --- moving a block ------------------------------------------------------------------


def move_target(source: tuple[int | str, ...], parent: tuple[int | str, ...],
                index: int) -> tuple[tuple[int | str, ...], int] | None:
    """Where a block dragged from `source` lands when dropped at `index` of
    the list under `parent`, counted after it was taken out (its own list
    and the lists after it shift by one). None: into itself or onto its
    own place."""
    if parent[: len(source)] == source:
        return None  # a repeat or an If into its own steps
    source_list, source_index = source[:-1], int(source[-1])
    depth = len(source_list)
    if parent == source_list:
        if index in (source_index, source_index + 1):
            return None
        return parent, index - 1 if index > source_index else index
    if parent[:depth] == source_list and len(parent) > depth and isinstance(parent[depth], int) \
            and parent[depth] > source_index:
        parent = (*parent[:depth], parent[depth] - 1, *parent[depth + 1:])
    return parent, index
