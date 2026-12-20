"""
Visual Agent Forge - Flow drafts
================================
What *Build a flow* does with a model's answer: split it into the flow,
task and agent files (`draft_parts`), repair what models get wrong in the
form (`repair_draft`, `repair_field_refs`), and check it as a whole
(`check_text`: YAML and schema errors, the files a draft brings along,
then the flow check). Also the builder's views of a flow: the tools'
data notes (`tool_notes`) and the outline the design review reads
(`outline`).

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from visual_agent_forge.backend.core import agent_loader, task_loader
from visual_agent_forge.backend.core.frontmatter import frontmatter_parts, repair_colon_values
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.schemas.task_files import TaskConfig
from visual_agent_forge.backend.services.flows.flow_check_service import FlowChecker, name_hint
from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderService
from visual_agent_forge.schemas.files import definition_slug
from visual_agent_forge.schemas.flows import FlowConfig, FlowProblem, FlowStep


# How the orchestrator's notes in place of an answer begin (a full
# context, the tool limit reached before a result)
NO_ANSWER = "(No answer:"


def check_text(text: str, project: ProjectContext, flow_id: str = "flow",
               new_tasks: set[str] | None = None, task_files: list[str] | None = None,
               agent_files: list[str] | None = None) -> list[FlowProblem]:
    """Checks flow file content as a whole: a file that does not parse or
    fit the flow schema gets those errors (the mapping check needs a valid
    flow), otherwise the problems of check_flow. `task_files` and
    `agent_files` are files a draft brings along: one that does not load is
    an error of its own (and not also a missing task or agent), the tasks
    are checked against the steps."""
    if not (text or "").strip():
        # gpt-oss with think "high" thought through the whole context twice
        # and answered nothing; "steps: Field required" sent it looking for
        # a mistake in a flow it had not written
        return [FlowProblem(severity="error", field="answer", message=(
            "The answer is empty: there is no flow to check. Write the whole flow file this time. (A thinking "
            "model can use up the context, num_ctx, with its thinking before it writes a word: then think "
            "less, or give the agent a larger num_ctx.)"))]
    if text.lstrip().startswith(NO_ANSWER):
        # The orchestrator's note in place of an answer (a full context, the
        # tool limit): read as YAML it gave "mapping values are not allowed
        # here" and sent two correction rounds of flint-1.1 (2026-12-10)
        # looking for a YAML mistake in a flow nobody had written
        return [FlowProblem(severity="error", field="answer", message=(
            f"There is no flow to check: {text.strip()} Write the whole flow file again, without explanations "
            "around it: short comments, every part the request does not change kept as it is, and less "
            "thinking before you write."))]
    if not text.lstrip().startswith("---") and "```" in text:
        # No code block was a flow (draft_parts took the whole answer): the
        # YAML error about the answer's first line would say nothing useful
        blocks = _code_blocks_closed(text)
        if blocks and not blocks[-1][1]:
            # Two causes: qwen3.8 wrote 14k tokens of a changed flow into a
            # full 32k context, and the flow block broke off before its
            # frontmatter ended; qwen4 mixed fences of four, five and six
            # backticks at a third of its context (2026-12-04), and "most
            # likely the context was full" sent it the wrong way
            fence = blocks[-1][2]
            return [FlowProblem(severity="error", field="answer", message=(
                f"The answer ends inside a code block opened with {fence}: no line closes it with that same "
                f"fence. Close each block with the fence it opened with (the flow in one ````markdown block, "
                "the ```python blocks inside it). If the answer was cut off instead (a full context, num_ctx), "
                "write the whole flow file again, shorter: no explanations around it, short comments, and keep "
                "every part the request does not change as it is."))]
        return [FlowProblem(severity="error", field="answer", message=(
            "The answer has no flow file: none of its code blocks starts with a frontmatter that holds "
            "'steps:' ('---', name, inputs, steps, '---'). Write the flow in one ````markdown block like that, "
            "the ```python blocks after the closing '---'."))]
    problems: list[FlowProblem] = []
    new_agents: set[str] = set()
    for agent_text in agent_files or []:
        name = name_in(agent_text)
        try:
            agent = agent_loader.load_from_text(agent_text, name or "agent")
            name = agent.name
            problems += _agent_problems(agent)
        except Exception as exc:
            problems.append(FlowProblem(severity="error", message=f"The agent file '{name or '?'}' of the "
                                        f"draft does not load: {exc}", field="agent file"))
        if name:
            new_agents |= {name, definition_slug(name)}
    drafted: dict[str, TaskConfig] = {}
    for task_text in task_files or []:
        name = name_in(task_text)
        try:
            task = task_loader.load_from_text(task_text, name or "task")
        except Exception as exc:
            problems.append(FlowProblem(severity="error", message=f"The task file '{name or '?'}' of the "
                                        f"draft does not load: {exc}", field="task file"))
            if name:
                new_tasks = (new_tasks or set()) | {name, definition_slug(name)}
            continue
        # Saved by the task inspector as <slug>.md: 'Categorize Emails' is categorize_emails
        drafted[task.name] = drafted[definition_slug(task.name)] = task
    loader = FlowLoaderService()
    whole = True  # False: parts of the flow were left out to check the rest
    # A syntax error in a python block is reported with the rest, not instead
    # of it: it hid a step without `script:` from Build a flow's last
    # correction (2026-12-11), which then fixed the one error it saw
    script_errors: list[str] = []
    try:
        config = loader.load_flow_from_text(text, flow_id or "flow", script_errors=script_errors)
    except ValidationError as exc:
        whole = False
        problems += [FlowProblem(severity="error", message=m) for m in script_errors]
        script_errors = []  # reported
        problems += [_schema_problem(error) for error in exc.errors()]
        # Invalid fields only (in the header: inputs, output, ...; in a step:
        # on_error on a tool step): check the flow without them, so the next
        # problems do not wait for the next round. A step that is wrong as a
        # whole (a loop without 'over') stops the check here.
        leave_out: set[Any] = set()
        for error in exc.errors():
            loc = tuple(error["loc"])
            if loc and loc[0] != "steps":
                leave_out.add(loc[0])
            elif len(loc) > 2 and isinstance(loc[-1], str) and loc[-1] not in _STEP_LISTS:
                leave_out.add(loc)
            else:
                return problems
        try:
            config = loader.load_flow_from_text(text, flow_id or "flow", leave_out=leave_out,
                                                script_errors=[])
        except Exception:
            return problems
        problems = [_on_error_hint(p, config) for p in problems]
    except Exception as exc:
        return problems + [FlowProblem(severity="error", message=m) for m in script_errors] + [
            FlowProblem(severity="error", message=str(exc))]
    problems += [FlowProblem(severity="error", message=m) for m in script_errors]
    checker = FlowChecker(config, project, None, new_tasks, new_agents)
    checker._tasks.update(drafted)
    checker.drafted = {"task": list(dict.fromkeys(t.name for t in drafted.values())),
                       "agent": [n for n in dict.fromkeys(name_in(a) for a in agent_files or []) if n]}
    # Unused only when every step was read: a left-out step may be the user
    return problems + checker.run() + (_unused_files(config.steps, checker.drafted) if whole else [])

def _unused_files(steps: list[FlowStep], drafted: dict[str, list[str]]) -> list[FlowProblem]:
    """A task or agent file the draft brings that no step names: qwen3.8
    wrote an agent for the merging step and then gave the step another
    one; Take over all would have saved the unused file."""
    named: dict[str, set[str]] = {"agent": set(), "task": set()}

    def walk(items: list[FlowStep] | None) -> None:
        for step in items or []:
            for kind, value in (("agent", step.agent_id), ("task", step.task_id)):
                if value:
                    named[kind] |= {value, definition_slug(value)}
            walk(step.steps)
            walk(step.then_steps)
            walk(step.else_steps)

    walk(steps)
    return [FlowProblem(severity="warning", field=f"{kind} file", message=(
        f"The draft brings the {kind} file '{name}', but no step uses it: give it to the step it was "
        f"written for ({kind}_id: {definition_slug(name)}) or leave the file out."))
        for kind in ("agent", "task") for name in drafted.get(kind, [])
        if name not in named[kind] and definition_slug(name) not in named[kind]]

# Top-level keys of a frontmatter, to tell flow, task and agent files apart
_TOP_KEY = re.compile(r"^([A-Za-z_]\w*):", re.MULTILINE)

_FENCE_LINE = re.compile(r"^[ \t]*(`{3,}|~{3,})")

_NEXT_FILE = re.compile(r"^[ \t]*(`{3,}|~{3,})[ \t]*(?:markdown|md|yaml)[ \t]*$")

# A code block opened inside a file's block: ```python (any language but a file's)
_INNER_OPEN = re.compile(r"^[ \t]*(`{3,}|~{3,})[ \t]*(?!markdown\b|md\b|yaml\b)[A-Za-z][\w+-]*[ \t]*(?:#\S*)?[ \t]*$")

def _code_blocks(answer: str) -> list[str]:
    return [body for body, _, _ in _code_blocks_closed(answer)]

def _code_blocks_closed(answer: str) -> list[tuple[str, bool, str]]:
    """The contents of an answer's code blocks. A block closes at a line
    with just its own fence (a flow in four backticks keeps its ```python
    blocks inside); one the model did not close runs to the end, as the
    chat reads it. Models also close a block at the end of a text line
    (`</code>````), or open the next file without closing: a line ending in
    the fence closes, and the same fence opening a markdown or yaml block
    ends the one before. A flow in three backticks with a ```python block
    inside: the inner block opens and closes within it (its closing fence
    is not the flow's end). With each block whether it ended before the
    answer did (one that runs to the end may be an answer cut off at the
    context limit, or closed with another fence than it opened with) and
    its opening fence."""
    lines, blocks, index = answer.split("\n"), [], 0
    while index < len(lines):
        opening = _FENCE_LINE.match(lines[index])
        if not opening:
            index += 1
            continue
        fence = opening.group(1)
        body, index, inner, closed = [], index + 1, 0, False
        while index < len(lines):
            line = lines[index]
            if line.strip() == fence:
                index += 1
                if inner:
                    inner -= 1
                    body.append(line)
                    continue
                closed = True
                break
            if _NEXT_FILE.match(line) and _NEXT_FILE.match(line).group(1) == fence:
                closed = True
                break  # the next file's opening line: read it as such
            if _INNER_OPEN.match(line) and _INNER_OPEN.match(line).group(1) == fence:
                inner += 1
                body.append(line)
                index += 1
                continue
            if not inner and line.rstrip().endswith(fence) and not line.rstrip().endswith(fence + fence[0]):
                body.append(line.rstrip()[: -len(fence)])
                index += 1
                closed = True
                break
            body.append(line)
            index += 1
        blocks.append(("\n".join(body).strip(), closed, fence))
    return blocks

_TASK_KEYS = {"input_variables", "output_format", "output_schema"}

@dataclass
class DraftParts:
    flow: str
    tasks: list[str] = field(default_factory=list)
    agents: list[str] = field(default_factory=list)
    # False: no code block was a flow, `flow` is the whole answer
    found_flow: bool = True

def draft_parts(answer: str) -> DraftParts:
    """The flow, task and agent files of an answer that gives them in code
    blocks, told apart by their top-level keys like the chat does (also
    when the YAML does not load); without a flow block the whole text is
    taken as the flow file."""
    flow, parts = None, DraftParts("")
    for body in _code_blocks(answer or ""):
        found = frontmatter_parts(body + "\n")
        if found is None and _unclosed_flow(body):
            # A flow whose frontmatter lacks its closing '---': still the flow
            # (the loader then says what is missing), not the whole answer
            found = (body, "")
        if found is None:
            continue
        keys = set(_TOP_KEY.findall(found[0]))
        if "steps" in keys and flow is None:
            flow = body + "\n"
        elif "model" in keys and "steps" not in keys:
            parts.agents.append(body + "\n")
        elif keys & _TASK_KEYS:
            parts.tasks.append(body + "\n")
    parts.flow = flow if flow is not None else (answer or "").strip()
    parts.found_flow = flow is not None
    return parts

_FRONTMATTER_OF = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", re.DOTALL)

def repair_draft(answer: str) -> tuple[str, list[FlowProblem]]:
    """The answer with the one YAML mistake repaired that has an unambiguous
    fix (a plain value with ': ', quoted) in each file's frontmatter, and a
    warning per file that says what was quoted: the next step gets a draft
    that loads, and its other problems in the same round."""
    notes: list[FlowProblem] = []
    for body in _code_blocks(answer or ""):
        if (dashed := _dashed_frontmatter(body)) is not None:
            # qwen4 opened its flow with '----' in its last round (2026-12-04):
            # no frontmatter, "no flow file", and the build was lost
            answer = answer.replace(body, dashed, 1)
            notes.append(FlowProblem(severity="warning", field="yaml", message=(
                f"The frontmatter of '{name_in(dashed) or '?'}' was marked with more than three dashes; made "
                "it '---' (the line before and after the frontmatter are exactly three dashes).")))
            body = dashed
        if (reopened := _early_closed_flow(body)) is not None:
            # gpt-oss closed the frontmatter after `inputs`: the block was no
            # flow then, and the check read the whole answer as YAML
            answer = answer.replace(body, reopened, 1)
            notes.append(FlowProblem(severity="warning", field="yaml", message=(
                "The flow's frontmatter ended before its steps (a '---' line above them), so the steps were "
                "outside it; moved the '---' after the last step (before the ```python block), with the key "
                "'steps:' above the list. The frontmatter holds everything up to and including the steps; '---' "
                "alone on a line ends it, once.")))
        elif _unclosed_flow(body):
            # The other unambiguous fix: the frontmatter's closing line, before
            # the first code block (or at the end)
            answer = answer.replace(body, _close_frontmatter(body), 1)
            notes.append(FlowProblem(severity="warning", field="yaml", message=(
                "The flow's frontmatter had no closing '---' line after its last step; added it (before the "
                "```python block). Write it yourself next time: '---' alone on a line ends the frontmatter.")))
    files = _code_blocks(answer or "") or [(answer or "").strip()]
    for body in files:
        found = _FRONTMATTER_OF.match(body)
        repaired = repair_colon_values(found.group(1)) if found else None
        if not repaired:
            continue
        answer = answer.replace(found.group(1), repaired[0], 1)
        keys = ", ".join(f"'{key}'" for key in dict.fromkeys(repaired[1]))
        notes.append(FlowProblem(severity="warning", field="yaml", message=(
            f"Put the value of {keys} in the file '{name_in(body) or '?'}' in quotes (it contains ': ', which "
            "YAML reads as a new key); done, the files below have it. Quote such values yourself next time.")))
    return answer, notes

# "'steps.x.results': the result of step 'x' is ... a list, without fields; use '{{ steps.x }}' itself."
_NO_FIELDS = re.compile(r"^'steps\.(\w+)\.(\w+)': .*without fields; use '\{\{ steps\.\1 \}\}' itself")

def repair_field_refs(flow: str, problems: list[FlowProblem]) -> tuple[str, list[FlowProblem]]:
    """A field of a result that is a list or text ('steps.paths.results'),
    which the check reported: the one fix is the step itself. Done in the
    flow, with a hint per reference, so a round goes to the other problems
    (gemma4 kept writing '.items' and '.results' through two corrections)."""
    pairs = sorted({(m.group(1), m.group(2)) for p in problems
                    if p.severity == "error" and (m := _NO_FIELDS.match(p.message))})
    notes = []
    for step_id, attr in pairs:
        flow = re.sub(rf"\bsteps\.{step_id}\.{attr}\b", f"steps.{step_id}", flow)
        notes.append(FlowProblem(severity="warning", step_id=step_id, message=(
            f"'steps.{step_id}.{attr}' became '{{{{ steps.{step_id} }}}}': the result of '{step_id}' is a list "
            f"or text without fields; done in the flow below. A loop's, a list script's or a text tool's "
            "result is the value itself, with no field around it.")))
    return flow, notes

def _dashed_frontmatter(body: str) -> str | None:
    """A file whose frontmatter opens with four or more dashes ('----'): the
    block with that line, and its closing one before the first code block,
    as '---'. A rule of dashes further down (Markdown) stays. None for any
    other block."""
    lines = body.split("\n")
    if not lines or not re.fullmatch(r"-{4,}[ \t]*", lines[0]):
        return None
    end = next((i for i, line in enumerate(lines[1:], 1) if line.startswith(("```", "~~~"))), len(lines))
    if not any(re.match(r"(name|steps|input_variables):", line) for line in lines[1:end]):
        return None
    lines[0] = "---"
    closing = next((i for i in range(1, end) if re.fullmatch(r"-{3,}[ \t]*", lines[i])), None)
    if closing is not None:
        lines[closing] = "---"
    return "\n".join(lines)

def _unclosed_flow(body: str) -> bool:
    """A flow file whose frontmatter opens but never closes."""
    lines = body.split("\n")
    return (bool(lines) and lines[0].strip() == "---" and any(line.startswith("steps:") for line in lines)
            and not any(line.strip() == "---" for line in lines[1:]))

def _early_closed_flow(body: str) -> str | None:
    """A flow block whose frontmatter closes before its top-level `steps:`
    or before the step list without that key (the next line that is not
    blank): the block with that `---` moved after the steps, before the
    first code block (a `---` below that is Markdown, a rule), and the key
    added. None for any other block."""
    lines = body.split("\n")
    if not lines or lines[0].strip() != "---":
        return None
    end = next((i for i, line in enumerate(lines[1:], 1) if line.strip() == "---"), None)
    if end is None:
        return None
    following = next((line for line in lines[end + 1:] if line.strip()), "")
    if following.startswith("steps:"):
        reopened = lines[:end] + lines[end + 1:]
    elif following.startswith("- id:"):
        # The step list itself, without its key (gpt-oss again)
        reopened = lines[:end] + ["steps:"] + lines[end + 1:]
    else:
        return None
    fence = next((i for i, line in enumerate(reopened) if line.startswith(("```", "~~~"))), len(reopened))
    if any(line.strip() == "---" for line in reopened[1:fence]):
        return None
    return _close_frontmatter("\n".join(reopened))

def _close_frontmatter(body: str) -> str:
    lines = body.split("\n")
    at = next((i for i, line in enumerate(lines[1:], 1) if line.startswith(("```", "~~~"))), len(lines))
    while at > 1 and not lines[at - 1].strip():
        at -= 1  # after the last step, not after the blank lines
    return "\n".join(lines[:at] + ["---"] + lines[at:])

def _agent_problems(agent: Any) -> list[FlowProblem]:
    """Tools a new agent names that VAF does not have; approvals it waives;
    a prompt with the task's placeholders (an agent's prompt is no template)."""
    from visual_agent_forge.backend.forge.tools import get_all_tools_map

    known = list(get_all_tools_map())
    problems = [FlowProblem(severity="error", field="agent file",
                            message=f"The agent '{agent.name}' of the draft names the tool '{tool}', which VAF does "
                                    f"not have.{name_hint(tool, known, show_all=False)}")
                for tool in agent.tools if tool != "*" and tool not in known]
    if agent.auto_approve:
        # A request may carry text from outside (example mails, pages): a
        # drafted agent that runs sending tools unasked would be its way in
        problems.append(FlowProblem(
            severity="error", field="agent file",
            message=f"The agent '{agent.name}' of the draft has auto_approve: "
                    f"{', '.join(agent.auto_approve)}. A drafted agent asks before every tool that needs "
                    "approval; leave auto_approve out (the person adds it to the agent file if they want)."))
    placeholders = sorted(set(re.findall(r"\{\{\s*([\w.]+)\s*\}\}", agent.system_prompt or "")))
    if placeholders:
        problems.append(FlowProblem(
            severity="warning", field="agent file",
            message=f"The prompt of the agent '{agent.name}' has {', '.join('{{ ' + p + ' }}' for p in placeholders)}: "
                    "an agent's prompt is not filled with values, the model reads them as written. The values "
                    "go into the task's prompt (its input_variables); the agent's prompt says who it is and "
                    "how it works."))
    return problems

_NAME_LINE = re.compile(r"^name:[ \t]*[\"']?([^\"'\n#]*?)[\"']?[ \t]*$", re.MULTILINE)

def name_in(text: str) -> str | None:
    """The name of a definition file, also when its YAML does not parse."""
    found = _NAME_LINE.search(text)
    return found.group(1) if found else None

# Keys under which a step holds further steps (an error location goes through them)
_STEP_LISTS = {"steps", "then", "else", "then_steps", "else_steps"}

def _on_error_hint(problem: FlowProblem, config: FlowConfig) -> FlowProblem:
    """on_error on a step: say where it belongs. Inside a loop that is the
    loop; elsewhere nothing goes on past a failed step."""
    if problem.field != "on_error" or "only available for loop steps" not in problem.message:
        return problem
    parent: Any = None
    loop: Any = None  # the innermost loop around the step (a condition may be between)
    steps: list[FlowStep] | None = config.steps
    for part in problem.step_path[:-1]:
        if isinstance(part, str):
            steps = parent.then_steps if part == "then" else parent.else_steps
        elif steps is not None and part < len(steps):
            parent = steps[part]
            steps = parent.steps
            if parent.type.value == "loop":
                loop = parent
    if loop is not None:
        hint = (f" It belongs to the loop '{loop.id}' around this step: move it there (on_error: collect), "
                "so a failed item is kept as an error entry and the loop goes on.")
    else:
        hint = " Only a loop can go on past a failed item; a failing step outside a loop stops the run."
    return problem.model_copy(update={"message": problem.message + hint})

def _schema_problem(error: Any) -> FlowProblem:
    """('steps', 1, 'then', 0, 'task_id') -> path [1, 'then', 0], field task_id"""
    loc = list(error["loc"])
    path: list[int | str] = []
    while len(loc) >= 2 and isinstance(loc[1], int) and loc[0] in ("steps", "then", "else", "then_steps", "else_steps"):
        if loc[0] != "steps":
            path.append(loc[0].removesuffix("_steps"))
        path.append(loc[1])
        loc = loc[2:]
    field_name = ".".join(str(part) for part in loc) or None
    message = error["msg"].removeprefix("Value error, ")
    if error.get("type") == "extra_forbidden" and len(loc) == 1 and path:
        message = _unknown_step_field(str(loc[0]))
    return FlowProblem(severity="error", message=message, step_path=path, field=field_name)

# What a model sets in an agent file, written on a step instead
_AGENT_OPTIONS = {"think", "options", "temperature", "num_ctx", "num_gpu", "model", "top_p", "top_k", "tools"}

def _unknown_step_field(name: str) -> str:
    if name in _AGENT_OPTIONS:
        return (f"'{name}' is no field of a step: an agent's model and options (think, temperature, num_ctx) "
                "are in its agent file (options: think: false), the same in every flow. Give the step an "
                "agent that has them: a new agent file in the draft, with a name of its own, or say in the "
                "answer what to change in the existing agent's file (a person changes it).")
    known = [n for n in FlowStep.model_fields if n not in ("id", "type")]
    return f"'{name}' is no field of a step; it would be ignored.{name_hint(name, known, show_all=False)}"

def tool_notes(text: str) -> list[str]:
    """'websearch: {results: [{title, url, snippet}]}' for every tool the
    flow's steps call: what each gives in a flow, for a reader of the draft."""
    from visual_agent_forge.backend.forge.tools import get_all_tools_map

    try:
        flow = FlowLoaderService().load_flow_from_text(text, "draft")
    except Exception:
        return []
    names: dict[str, None] = {}

    def walk(steps: list[FlowStep] | None) -> None:
        for step in steps or []:
            if step.type.value == "tool" and step.tool:
                names[step.tool] = None
            walk(step.steps)
            walk(step.then_steps)
            walk(step.else_steps)

    walk(flow.steps)
    tools = get_all_tools_map()
    return [f"{name}: {getattr(tools[name], 'data_note', '') or '-'}" for name in names if name in tools]

def outline(text: str, project: ProjectContext, agent_files: list[str] | None = None) -> list[str]:
    """The draft's steps as facts a reviewer checks the design against: what
    runs on a model (and with how many tools), what a loop goes over, where
    a person reviews, what needs approval. Empty when the flow does not load."""
    try:
        flow = FlowLoaderService().load_flow_from_text(text, "draft")
    except Exception:
        return []
    agents: dict[str | None, Any] = {}
    for agent_text in agent_files or []:
        try:
            agent = agent_loader.load_from_text(agent_text, name_in(agent_text) or "agent")
            agents[agent.name] = agents[definition_slug(agent.name)] = agent
        except Exception:
            continue
    lines: list[str] = []

    def agent_tools(agent_id: str | None) -> str:
        """Model, thinking and tools: whether the judging step got the large
        model with thinking and the rest small ones is seen before saving."""
        if agent_id not in agents:
            try:
                agents[agent_id] = agent_loader.load_from_file(agent_loader.agent_file(project, agent_id)[1])
            except Exception:
                return "unknown agent"
        agent = agents[agent_id]
        think = getattr(agent.options, "think", None) if agent.options else None
        parts = [agent.model] if agent.model else []
        if think is False:
            parts.append("thinking off")
        elif think not in (None, True):
            parts.append(f"thinking {think}")
        parts.append("no tools" if not agent.tools else f"{len(agent.tools)} tool(s)")
        return ", ".join(parts)

    def walk(steps: list[FlowStep], depth: int, reviewed: bool) -> None:
        indent = "  " * depth
        for step in steps:
            kind = step.type.value
            if kind == "agent":
                text = f"model: agent `{step.agent_id}` ({agent_tools(step.agent_id)}), task `{step.task_id}`"
            elif kind == "tool":
                text = f"tool `{step.tool}`, no model"
                if step.approve:
                    text += ", runs without asking (approve: true)" + ("" if reviewed else ", NO review before it")
            elif kind == "script":
                text = (f"script `{step.script}`, no model" if "\n" not in (step.script or "").strip()
                        else "script with its code in `script:` (it belongs in a python block), no model")
            elif kind == "hitl":
                text = "a person reviews" + (f" ({', '.join(f.name for f in step.form)})" if step.form else "")
            elif kind == "decision":
                text = f"decision model: {', '.join(step.questions or {})}"
            elif kind == "loop":
                target = step.loop_over if step.loop_over is not None else (step.over or step.items)
                text = f"repeats for each item of {str(target).strip()}"
            elif kind == "condition":
                text = f"if {step.condition}"
            else:
                text = f"runs flow `{step.flow_ref}`"
            lines.append(f"{indent}- `{step.id}`: {text}")
            reviewed = reviewed or kind == "hitl"
            if kind == "loop" and step.steps:
                walk(step.steps, depth + 1, reviewed)
            for marker, branch in (("then", step.then_steps), ("else", step.else_steps)):
                if branch:
                    lines.append(f"{indent}  {marker}:")
                    walk(branch, depth + 2, reviewed)

    walk(flow.steps, 0, False)
    return lines


def _fenced(body: str) -> str:
    """A file in a markdown block whose fence is longer than any backtick
    run inside it (a flow holds ```python blocks)."""
    longest = max((len(run) for run in re.findall(r"`+", body)), default=0)
    fence = "`" * max(4, longest + 1)
    return f"{fence}markdown\n{body.strip()}\n{fence}"


def carry_over(answer: str, previous: str) -> str | None:
    """A correction that answers with a changed file but no flow ("change
    only what the error names"): the previous round's answer with this
    answer's files in place of those of the same name, the others kept.
    None when the answer has its flow or the previous one had none.

    Before, such an answer was completed with the flow the build started
    from: inkling-2-small's new planner flow (2026-12-10) became the
    unchanged copy plus the corrected task, and the review judged that."""
    parts = draft_parts(answer)
    if parts.found_flow or not (parts.tasks or parts.agents):
        return None
    before = draft_parts(previous or "")
    if not before.found_flow:
        return None
    replaced = {name_in(text) for text in parts.tasks + parts.agents}
    kept = [text for text in before.tasks + before.agents if name_in(text) not in replaced]
    blocks = [_fenced(before.flow)] + [_fenced(text) for text in kept]
    return (answer or "").rstrip() + "\n\n" + "\n\n".join(blocks) + "\n"


def keep_used_files(answer: str, previous: str) -> tuple[str, list[str]] | None:
    """A correction that sends its flow but leaves out task or agent files
    of the round before that the flow still names: the answer with those
    files added, and their names. None when nothing is missing.

    mistral-5-nano (2026-12-20) fixed one script and sent the flow alone:
    its three tasks and two agents were gone, and the check reported six
    errors for files that had been right."""
    parts = draft_parts(answer)
    if not parts.found_flow:
        return None
    before = draft_parts(previous or "")
    sent = {name_in(text) for text in parts.tasks + parts.agents}
    kept = [text for text in before.tasks + before.agents
            if (name := name_in(text)) and name not in sent and re.search(
                rf"\b(?:agent_id|task_id):\s*[\"']?{re.escape(name)}[\"']?\s*$", parts.flow, re.MULTILINE)]
    if not kept:
        return None
    names = [name_in(text) or "?" for text in kept]
    return (answer or "").rstrip() + "\n\n" + "\n\n".join(_fenced(text) for text in kept) + "\n", names
