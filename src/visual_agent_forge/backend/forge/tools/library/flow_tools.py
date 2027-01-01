"""
Visual Agent Forge - Flow Tools
===============================
Lets an agent (e.g. Trico) hand a job to a flow of the project: see which
flows there are and what they need (list_flows), start one (start_flow,
with the user's approval) and read a run's state (get_flow_run); and
checks a flow draft (check_flow_draft): an agent before it answers, or the
flow vaf_build_flow after each draft and correction (in flows it returns
data: the error count decides on another round); and lists what a flow of
the project can use (flow_building_blocks), so a builder takes names and
arguments instead of guessing them.

- A run is started, not awaited: flows have reviews that wait for the
  user, and their agent steps need the model the caller is using. The run
  gets a session of its own; when it stops (done, failed, waiting for a
  review), the caller's chat session gets a note that its next turn hands
  to the model (see session_notices).
- Runs live on the server's event loop; tools run in the job's worker
  thread, so the calls are handed to that loop (`_event_loop`).
- Not in flows, and not from an agent step of a flow: a flow runs other
  flows with a 'flow' step.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Annotated, Any

from pydantic import Field

from visual_agent_forge.backend.forge.tools.library.file_read_tool import piece_chars
from visual_agent_forge.backend.forge.tools.library.file_write_tool import check_text_file
from visual_agent_forge.backend.forge.tools.path_resolver import display_path, session_output_path
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.schemas.flows import FlowProblem, problems_text
from visual_agent_forge.schemas.tools import ToolCategory

TIMEOUT_S = 60
MAX_DEFAULT_CHARS = 40
FLOW_NOTE = "A flow runs another flow with a 'flow' step (a sub-flow)."


def _manager():
    # Imported late: the flow services import the job service, which imports the tools
    from visual_agent_forge.backend.services.flows.flow_run_manager import flow_run_manager
    return flow_run_manager


def _on_loop(loop: asyncio.AbstractEventLoop | None, coro: Any) -> Any:
    if loop is None or not loop.is_running():
        coro.close()
        raise RuntimeError("Flows can only be started from a running VAF server.")
    return asyncio.run_coroutine_threadsafe(coro, loop).result(timeout=TIMEOUT_S)


def _short(value: Any) -> str:
    text = str(value).replace("\n", " / ")
    return text if len(text) <= MAX_DEFAULT_CHARS else text[:MAX_DEFAULT_CHARS] + "…"


def describe_inputs(fields: list[Any]) -> list[str]:
    lines = []
    for field in fields:
        kind = field.type.value
        if field.options:
            kind += " of " + ", ".join(field.options)
        need = "required" if field.required and field.default in (None, "", []) else "optional"
        if field.default not in (None, "", []):
            need += f", default {_short(field.default)}"
        text = f"    - {field.name} ({kind}; {need})"
        if field.description or field.label:
            text += f": {field.description or field.label}"
        lines.append(text)
    return lines


@ollama_tool(
    category=ToolCategory.AGENT,
    in_flows=False,
    flow_note=FLOW_NOTE,
    description=(
        "Lists the flows of this project: id, name, what each does, and its inputs (type, required or "
        "optional with default, choices). Call it before start_flow."
    ),
)
def list_flows(_project: ProjectContext) -> str:
    infos = _manager().executor.flow_loader.list_flow_infos(Path(_project.path))
    if not infos:
        return "This project has no flows."
    # The ids first: a head line that survives when an older turn's result
    # is shortened to an outline
    lines = [f"Flows ({len(infos)}): {', '.join(info.id for info in infos)}", ""]
    for info in infos:
        config = info.config
        lines.append(f"- {info.id}: {config.name}" + (f" — {config.description.strip()}" if config.description else ""))
        lines.extend(describe_inputs(config.inputs) or ["    (no declared inputs)"])
    return "\n".join(lines)


@ollama_tool(
    category=ToolCategory.AGENT,
    in_flows=False,
    flow_note=FLOW_NOTE,
    requires_approval=True,
    description=(
        "Starts a flow of this project in the background (the user approves the start). 'inputs' fill "
        "its start form, e.g. {\"recipient\": \"...\", \"items\": \"...\"}; leave out optional inputs "
        "you do not know. Returns the execution_id at once: reviews of the flow happen in the Flows "
        "view, and when the run stops you get a system note in this chat."
    ),
)
def start_flow(
    _project: ProjectContext,
    _session_id: str,
    _event_loop: Any,
    flow_id: Annotated[str, Field(description="The flow's id from list_flows, e.g. 'write_invoice'")],
    inputs: Annotated[
        dict[str, Any] | None,
        Field(default=None, description="Values for the flow's inputs, by input name"),
    ] = None,
    _flow_exec_id: str | None = None,
) -> str:
    if _flow_exec_id:
        raise PermissionError("An agent step of a flow cannot start flows; the flow uses a 'flow' step.")
    from visual_agent_forge.backend.services.flows.flow_loader_service import FlowNotFoundError
    from visual_agent_forge.backend.services.flows.flow_run_manager import FlowCheckFailed, FlowInputInvalid
    from visual_agent_forge.schemas.flow_runs import FlowRunRequest

    manager = _manager()
    request = FlowRunRequest(inputs=inputs or {}, notify_session_id=_session_id)
    try:
        run = _on_loop(_event_loop, manager.start(_project, flow_id, request))
    except FlowNotFoundError:
        ids = [info.id for info in manager.executor.flow_loader.list_flow_infos(Path(_project.path))]
        return f"Error: there is no flow '{flow_id}'. Flows: {', '.join(ids) or 'none'}."
    except FlowInputInvalid as exc:
        return f"Error: {exc}. list_flows shows the inputs; ask the user for missing values."
    except FlowCheckFailed as exc:
        problems = "; ".join(p.message for p in exc.problems)
        return f"Error: the flow has problems and was not started: {problems}"
    name = manager.executor.flow_loader.load_flow_by_id(flow_id, Path(_project.path)).name
    return (
        f"Started flow '{name}' (execution_id {run.execution_id}, session {run.session_id}). It runs "
        f"in the background. The user follows it in the Flows view: Flows in the left menu, the flow "
        f"'{name}' in the Flow selector, the run in the Run selector (the newest on top, with its time "
        "and 'running'); the steps in the middle show its progress, and a review waits there. Not in "
        "the panel beside the chat: tell the user where to look. You cannot write on your own: do not promise to report back. When "
        "it stops or waits for a review, you learn it with the user's next message (a system note); "
        "say so, e.g. 'when you write again, I'll know how it went'. get_flow_run shows its state now."
    )


@ollama_tool(
    category=ToolCategory.AGENT,
    in_flows=False,
    flow_note=FLOW_NOTE,
    # A run's results hold what its steps read (web pages, mails, files)
    external_content=True,
    description=(
        "The state of a flow run started with start_flow: running, waiting for the user's review, "
        "failed, or completed with its result (shortened) and the documents it made. To discuss a "
        "result, read it whole: 'start' pages through the result, 'step' reads one step's result "
        "(the report lists the step ids), e.g. the sources a dossier was written from, and 'find' "
        "reads only the parts holding a text (the section under its heading), e.g. one source's "
        "summary by its file name; a text not in the result (or the step) is looked up in every step: "
        "the answer reads it from the smallest step holding it and names the others. 'save_as' saves the whole result (or the step's) as a file in your "
        "work folder, without reading it: to keep, read by section (read_file), change or add to the "
        "knowledge base."
    ),
)
def get_flow_run(
    _project: ProjectContext,
    _event_loop: Any,
    execution_id: Annotated[str, Field(description="The execution_id start_flow returned")],
    step: Annotated[
        str | None,
        Field(default=None, description="A step id (or path such as 'summarize[2].one') whose result to read"),
    ] = None,
    start: Annotated[
        int, Field(default=0, ge=0, description="Read from this character on (the report says where to go on)"),
    ] = 0,
    find: Annotated[
        str | None,
        Field(default=None, description="Only the parts holding this text, e.g. a file name or a heading"),
    ] = None,
    save_as: Annotated[
        str | None,
        Field(default=None, description="A file name, e.g. 'book_summary.md': saves the result (or the step's) "
                                        "whole in your work folder instead of showing it"),
    ] = None,
    _session_id: str = "",
    _num_ctx: int = 0,
) -> str:
    from visual_agent_forge.backend.services.flows import flow_report
    from visual_agent_forge.backend.services.flows.flow_run_manager import FlowRunNotFound

    manager = _manager()
    try:
        run = _on_loop(_event_loop, manager.get(_project, execution_id))
    except FlowRunNotFound:
        return f"Error: there is no flow run '{execution_id}' in this project."
    try:
        name = manager.executor.flow_loader.load_flow_by_id(run.flow_id, Path(_project.path)).name
    except Exception:
        name = run.flow_id  # the flow file was renamed or deleted since
    if step is None and not start and not find and not save_as:
        return flow_report.describe(run, name, with_steps=True)
    if step is None:
        if run.output is None:
            if find and not save_as:
                return _find_in_steps(run, find, "the result (there is none yet)", flow_report,
                                      piece_chars(_num_ctx, default=flow_report.PAGE_CHARS))
            return f"Flow '{name}' has no result yet ({run.status.value})."
        value, where = run.output, "the result"
    elif step in run.results:
        value, where = run.results[step], f"step '{step}'"
    elif step in run.steps and run.steps[step].result is not None:
        value, where = run.steps[step].result, f"step '{step}'"
    else:
        return (f"Error: step '{step}' has no result in this run. Steps with results: "
                f"{', '.join(flow_report.steps_with_results(run)) or 'none yet'}.")
    args = (f", step='{step}'" if step else "") + (f", find='{find}'" if find else "")
    if find:
        parts = flow_report.find_parts(flow_report.as_text(value), find)
        if parts is None:
            return _find_in_steps(run, find, where, flow_report,
                                  piece_chars(_num_ctx, default=flow_report.PAGE_CHARS), skip=step)
        value = parts
    if save_as:
        return _save_result(_project, _session_id, flow_report.as_text(value), save_as, where)
    size = piece_chars(_num_ctx, default=flow_report.PAGE_CHARS)
    return flow_report.page(value, start, f"get_flow_run(execution_id{args}, start={{next}})", size)


def _find_in_steps(run: Any, find: str, where: str, flow_report: Any, size: int, skip: str | None = None) -> str:
    """A text not where the agent looked: the steps that hold it, and its
    parts from the smallest of them. Trico looked for the URL of a source by
    its title in a Collect sources run's result, ten calls answered only
    "not in the result", one read 45,000 characters of page texts."""
    names = [s for s in flow_report.steps_with_results(run) if s != skip]
    top = [s for s in names if s in run.results]
    needle = find.lower().strip()
    found = []
    # Top-level results first: a loop's result holds its iterations', whose
    # paths would only repeat the hits
    for group in (top, [s for s in names if s not in run.results]):
        for name in group:
            value = run.results[name] if name in run.results else run.steps[name].result
            text = flow_report.as_text(value)
            hits = text.lower().count(needle) if needle else 0
            if hits:
                found.append((len(text), name, hits, text))
        if found:
            break
    if not found:
        return (f"'{find}' is not in {where} nor in any step's result. Steps with results: "
                f"{', '.join(names) or 'none yet'}.")
    found.sort()
    chars, name, hits, text = found[0]
    others = ", ".join(f"'{n}' ({h} {'hit' if h == 1 else 'hits'}, {c:,} characters)"
                       for c, n, h, _ in found[1:])
    head = (f"'{find}' is not in {where}; it is in step '{name}' ({hits} {'hit' if hits == 1 else 'hits'}, "
            f"{chars:,} characters), the smallest step holding it"
            + (f"; also in {others}" if others else "") + ". Its parts:\n\n")
    # Many hits make long parts: paged as any result, the next call named
    parts = flow_report.find_parts(text, find) or ""
    return head + flow_report.page(parts, 0, f"get_flow_run(execution_id, step='{name}', find='{find}', "
                                             "start={next})", size)


def _save_result(project: ProjectContext, session_id: str, text: str, name: str, where: str) -> str:
    """The result as a file, written by VAF: a model copying 50,000
    characters with write_text_file would shorten them (and pay for them
    twice)."""
    check_text_file(name, text)
    target = session_output_path(project, session_id, name)
    if target.exists():
        raise ValueError(f"'{target.name}' exists already in your work folder: give another name.")
    target.write_text(text, encoding="utf-8")
    return (f"Saved {where} as {display_path(project, target)} ({len(text):,} characters). Read it with "
            "read_file (its outline, then one part with section), change it with edit_text_file.")


# The last report and its error count per chat session: the same problems
# twice mean the agent is going round in circles, more errors than before
# that its rewrite broke what was right; the tool says so (small models
# rarely notice)
_last_report: dict[str, tuple[str, int]] = {}
SAME_AGAIN = ("These are the same problems as at your last check. Do not check again: answer with the "
              "flow as it is and name these problems in your explanation, so the user can decide.")
WORSE = ("Your change made it worse ({before} -> {now} errors). Take your previous version again and change "
         "only the places the first error names; copy everything else unchanged.")


@ollama_tool(
    category=ToolCategory.AGENT,
    read_only=True,
    data_note="{errors, warnings, report, answer, flow, task_files, agent_files, outline}: answer is the text "
              "checked, flow the flow file found in it, task_files and agent_files the new files it brings, "
              "outline its steps as lines (what runs on a model, loops, reviews)",
    description=(
        "Checks a flow file you drafted, as the Flows editor would, before you give it to the user: "
        "YAML and schema errors, unknown agents, tasks, tools and arguments (with the closest known "
        "name), unmapped task variables, references to steps that are not available. Pass the complete "
        "file (or your whole answer with the flow and its new task and agent in code blocks). Fix the errors by "
        "changing only the places they name, and check again; warnings are hints."
    ),
)
def check_flow_draft(
    _project: ProjectContext,
    _session_id: str,
    flow_text: Annotated[str, Field(
        description="The complete flow file, or a whole answer with the flow (and a new task) in code blocks"
    )],
    task_text: Annotated[str, Field(
        description="The complete new task file your answer brings along (frontmatter and prompt), if any"
    )] = "",
    new_tasks: Annotated[str, Field(
        description="Ids of further new tasks your answer brings, comma-separated; they count as existing"
    )] = "",
    example_inputs: Annotated[str | dict[str, Any] | None, Field(
        description="Values for the flow's inputs as 'name: value' lines: a flow without errors then runs on "
                    "them as a trial (reading tools and its Python scripts; agents, sending and reviews as "
                    "samples), and what fails there counts as an error"
    )] = None,
    current_flow: Annotated[str | None, Field(
        description="The flow file the answer changes, if it changes one: an answer that only changes a task "
                    "or an agent of it is checked with this flow as it is"
    )] = None,
    previous_answer: Annotated[str, Field(
        description="In a correction round, the whole answer of the round before: an answer with only the "
                    "changed files is checked with that round's flow and its other files"
    )] = "",
    _json_output: bool = False,
) -> str | dict[str, Any]:
    from visual_agent_forge.backend.services.flows.flow_draft import (
        carry_over,
        check_text,
        draft_parts,
        keep_used_files,
        outline,
        repair_draft,
        repair_field_refs,
        tool_notes,
    )
    from visual_agent_forge.backend.services.flows.flow_versions import replaced_files

    # In a flow the next step takes the files from this result: a value with
    # ': ' that breaks the YAML is quoted here (and reported), not a round
    # later by the model. In a chat the answer stays the model's to fix.
    repaired: list = []
    # The round before's flow and files, not the flow the build started from
    merged = carry_over(flow_text, previous_answer) if previous_answer.strip() else None
    if merged is not None:
        flow_text = merged
    # The flow sent again, some of its files not: those of the round before
    kept = keep_used_files(flow_text, previous_answer) if previous_answer.strip() and merged is None else None
    if kept is not None:
        flow_text = kept[0]
    if _json_output:
        flow_text, repaired = repair_draft(flow_text)
    parts = draft_parts(flow_text)
    flow, task_files = parts.flow, parts.tasks
    if not parts.found_flow and (current_flow or "").strip() and (parts.tasks or parts.agents):
        # "Change only this task" answered with the task alone: the flow stays
        # as it is (qwen3.8 did right, and the check asked it for a flow file)
        flow = (current_flow or "").strip() + "\n"
    if task_text.strip():
        task_files = draft_parts(task_text).tasks or [task_text.strip()]
    tasks = {name.strip() for name in new_tasks.split(",") if name.strip()}
    problems = repaired + check_text(flow, _project, "draft", tasks, task_files, parts.agents)
    if merged is not None:
        problems.insert(0, FlowProblem(severity="warning", field="answer", message=(
            "The answer had no flow, only changed files: checked with the flow and the other files of the "
            "round before, these files in place of theirs.")))
    if kept is not None:
        problems.insert(0, FlowProblem(severity="warning", field="answer", message=(
            f"The answer had the flow but not the file(s) {', '.join(repr(n) for n in kept[1])} it uses; "
            "kept them from the round before. Send every task and agent file the flow needs with it.")))
    if _json_output:
        # The unambiguous field fixes ('.results' on a list), then the check again
        fixed, notes = repair_field_refs(flow, problems)
        if notes:
            flow_text = flow_text.replace(flow.strip(), fixed.strip(), 1)
            flow = fixed
            problems = repaired + notes + check_text(flow, _project, "draft", tasks, task_files, parts.agents)
    if _json_output:
        # Build a flow's "Take over all" never overwrites; in a chat the person may
        # mean to change a file (the inspector saves over it)
        problems += replaced_files(_project, task_files, parts.agents, flow)
    trial: list[str] = []
    if example_inputs and not any(p.severity == "error" for p in problems):
        problems += _trial(flow, _project, _session_id, example_inputs, task_files, trial)
    report = problems_text(problems)
    errors = sum(p.severity == "error" for p in problems)
    if _json_output:
        # A flow decides on another round itself: no advice for a chat
        return {"errors": errors, "warnings": len(problems) - errors, "report": report, "answer": flow_text,
                "flow": flow, "task_files": task_files, "agent_files": parts.agents,
                "outline": outline(flow, _project, parts.agents),
                # One line on what the trial ran ("" without a trial)
                "trial": trial[0] if trial else "",
                # What the flow's tools give: a reviewer judges data it does not see otherwise
                "tool_notes": tool_notes(flow)}
    last = _last_report.pop(_session_id, None)
    if trial:
        report = f"{report}\n{trial[0]}"
    if not problems:
        return report
    _last_report[_session_id] = (report, errors)
    if last and last[0] == report:
        return f"{report}\n\n{SAME_AGAIN}"
    if last and errors > last[1]:
        return f"{report}\n\n{WORSE.format(before=last[1], now=errors)}"
    return report


def _trial(flow: str, project: ProjectContext, session_id: str, example_inputs: str | dict[str, Any],
           task_files: list[str], summary: list[str]) -> list:
    """The draft run on the example inputs (see flow_trial). The tool runs
    in a worker thread, so the trial gets an event loop of its own."""
    from visual_agent_forge.backend.core import task_loader
    from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderService
    from visual_agent_forge.backend.services.flows.flow_trial import try_draft
    from visual_agent_forge.schemas.files import definition_slug

    tasks: dict[str, Any] = {}
    for text in task_files:
        try:
            task = task_loader.load_from_text(text, "task")
            tasks[task.name] = tasks[definition_slug(task.name)] = task
        except Exception:
            continue  # the check reported it
    config = FlowLoaderService().load_flow_from_text(flow, "draft")
    return asyncio.run(try_draft(config, project, session_id, example_inputs, tasks, summary))


def _default(value: Any) -> str:
    """'="INBOX"' for a short default: what an argument means (the folder
    the mail is in, not the trash) shows in its default."""
    if isinstance(value, (bool, int, float)):
        return f"={value}"
    if isinstance(value, str) and value and len(value) <= 20:
        return f'="{value}"'
    return ""


# Tools for writing flows, not for a flow's work
_AUTHORING_TOOLS = {"check_flow_draft", "flow_building_blocks"}


@ollama_tool(
    category=ToolCategory.AGENT,
    read_only=True,
    data_note="text: the project's agents, tasks, flows and tools, for a flow draft",
    description=(
        "What a flow of this project can use, before you write one: its agents, its tasks with their "
        "variables and answer fields, its flows with their inputs, and every tool for a tool step with its "
        "arguments (* = required) and the fields of its data. Use only these names. With current_flow, also "
        "the complete files of the project's agents and tasks that flow uses, to change them."
    ),
)
def flow_building_blocks(
    _project: ProjectContext,
    current_flow: Annotated[str | None, Field(
        default=None, description="A flow's complete file that is to be changed: its agents' and tasks' files come along")] = None,
) -> str:
    from visual_agent_forge.backend.core import agent_loader, task_loader
    from visual_agent_forge.backend.forge.tools import get_all_tools_map

    builtin = set(agent_loader.builtin_agent_ids())
    lines = ["Agents of this project (agent_id):"]
    for agent_id in agent_loader.agent_ids(_project.agents_dir):
        if agent_id in builtin:
            continue
        try:
            agent = agent_loader.load_from_file(agent_loader.agent_file(_project, agent_id)[1])
            tools = f"{len(agent.tools)} tool(s)" if agent.tools else "no tools: text in, text out"
            # Which model: the builder gives the judging step the largest one
            # and the rest small ones (skill flow_authoring, a model per step)
            tools = f"model {agent.model}; {tools}" if agent.model else tools
            # How much one call may hold: the builder sizes a step's data by it
            num_ctx = agent.options.num_ctx if agent.options else None
            tools += f"; context {num_ctx:,} tokens" if num_ctx else "; context: Ollama's default"
            # The skill wants thinking on for the agent that judges a whole
            # text: without this the builder took data_extractor (think:
            # false) for a meeting transcript, unseen
            think = getattr(agent.options, "think", None) if agent.options else None
            if think is False:
                tools += "; thinking off"
            elif think not in (None, True):
                tools += f"; thinking {think}"
        except Exception:
            tools = "file does not load"
        lines.append(f"- {agent_id} ({tools})")
    lines.append("\nTasks of this project (task_id(variables) -> answer fields):")
    for task in task_loader.list_tasks(_project.tasks_dir):
        if task.builtin or task_loader.is_builtin(task.task_id):
            continue  # Build a flow's own tasks: not building blocks of other flows
        schema = task.config.output_schema
        fields = sorted(schema["properties"]) if isinstance(schema, dict) and isinstance(schema.get("properties"), dict) else []
        answer = f" -> {{{', '.join(fields)}}}" if fields else f" -> {task.config.output_format}"
        about = f": {task.config.description.strip()}" if task.config.description else ""
        lines.append(f"- {task.task_id}({', '.join(task.config.input_variables)}){answer}{about}")
    lines.append("\nFlows of this project (flow_ref: inputs):")
    for info in _manager().executor.flow_loader.list_flow_infos(Path(_project.path)):
        if info.builtin:
            continue  # Build a flow itself
        inputs = ", ".join(f.name + ("*" if f.required and f.default in (None, "", []) else "") for f in info.config.inputs)
        lines.append(f"- {info.id}: {inputs or '-'}")
    lines.append("\nTools for tool steps (tool(arguments, * = required) -> data):")
    for name, tool in get_all_tools_map().items():
        if not getattr(tool, "in_flows", True) or name in _AUTHORING_TOOLS:
            continue
        model = getattr(tool, "args_model", None)
        fields = {n: f for n, f in (model.model_fields.items() if model else []) if not n.startswith("_")}
        args = ", ".join(n + ("*" if f.is_required() else _default(f.default)) for n, f in fields.items())
        data = f" -> {tool.data_note}" if getattr(tool, "data_note", None) else ""
        approval = " [needs approve: true]" if getattr(tool, "requires_approval", False) else ""
        lines.append(f"- {name}({args}){approval}: {tool.get_summary(max_len=90)}{data}")
    used = _used_files(_project, current_flow) if current_flow and current_flow.strip() else []
    if used:
        lines.append("\nFiles of the agents and tasks the flow to change uses. Leave out the ones you keep as "
                     "they are. To change one only this flow uses, answer with its complete file under the same "
                     "name: it replaces the project's file. One another flow uses too stays as it is: answer "
                     "with the changed file under the name given for it, and use that name in this flow.")
        lines += [f"\n{path} ({note}):\n````markdown\n{text.strip()}\n````" for path, note, text in used]
    return "\n".join(lines)


def _used_files(project: ProjectContext, flow_text: str) -> list[tuple[str, str, str]]:
    """(path, note, text) of the project's own agent and task files a flow
    names, nested steps too; the note says whether another flow uses it
    (then a change goes into a copy, name_v2). A built-in one without a
    project copy is VAF's, not the project's to change."""
    from visual_agent_forge.backend.core import agent_loader, task_loader
    from visual_agent_forge.backend.services.flows.flow_versions import (
        next_version,
        own_flow_ids,
        users_of,
    )

    try:
        flow = _manager().executor.flow_loader.load_flow_from_text(flow_text, "flow")
    except Exception:
        return []  # a broken flow: the draft step sees it whole anyway
    agents: dict[str, None] = {}
    tasks: dict[str, None] = {}

    def walk(steps: list[Any] | None) -> None:
        for step in steps or []:
            if step.agent_id:
                agents[step.agent_id] = None
            if step.task_id:
                tasks[step.task_id] = None
            for nested in (step.steps, step.then_steps, step.else_steps):
                walk(nested)

    walk(flow.steps)
    paths = []
    for agent_id in agents:
        try:
            paths.append(("agent", agent_loader.agent_file(project, agent_id)[1]))
        except Exception:
            continue
    for task_id in tasks:
        try:
            paths.append(("task", task_loader.task_file(project.tasks_dir, task_id)))
        except Exception:
            continue
    root = Path(project.path).resolve()
    this_flow = own_flow_ids(project, flow_text)
    found = []
    for kind, path in paths:
        path = path.resolve()
        if not path.is_relative_to(root):
            continue
        others = [f for f in users_of(project, kind, path.stem) if f not in this_flow]
        def exists(n: str, kind: str = kind) -> bool:
            return _defined(project, kind, n)
        note = (f"also used by flow {', '.join(others)}: a change goes into a copy named "
                f"{next_version(path.stem, exists)}" if others else "only this flow uses it")
        found.append((path.relative_to(root).as_posix(), note, path.read_text(encoding="utf-8")))
    return found


def _defined(project: ProjectContext, kind: str, name: str) -> bool:
    from visual_agent_forge.backend.core import agent_loader, task_loader

    try:
        if kind == "agent":
            agent_loader.agent_file(project, name)
        else:
            task_loader.task_file(project.tasks_dir, name)
        return True
    except Exception:
        return False
