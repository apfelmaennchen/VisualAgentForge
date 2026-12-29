"""
Visual Agent Forge - Run Record
===============================
One Markdown document per flow run that shows what happened, for a person
who was not there: the inputs, every step in order with what went in and
what came out, for agent steps the instruction, each tool call with its
approval and the answer, for decisions the probabilities, for reviews what
the person saw and answered, and the result.

Nothing is recorded for it: it is put together from what VAF keeps anyway,
the run's state, the session history (agent turns, found by the run id in
their telemetry) and the append-only tool call log. It is written into the
run's work folder when the run ends and on request, so it stays when the
run is removed from the run history. What the record cannot show yet is
named at its end.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.forge.tools.path_resolver import session_dir
from visual_agent_forge.backend.models.audit import ToolCallLog
from visual_agent_forge.backend.models.chat import SessionTurn
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.schemas.flow_runs import FlowRunState, StepRunState

VALUE_CHARS = 3_000  # inputs and results per step
PROMPT_CHARS = 6_000  # an agent's instruction
THINKING_CHARS = 1_500
TOOL_RESULT_CHARS = 500

# What VAF does not keep yet, so a record cannot show it (said in every record)
NOT_RECORDED = [
    "which version of the flow, agent, task, skill and script files ran (a file changed later is not seen)",
    "the exact model behind a name (its digest; a new `ollama pull` may change it)",
    "what a decision step was asked (the text and the criteria) and with which model",
]


@dataclass
class AgentTurn:
    """An agent call of the run, from the session history."""

    job_id: str
    session_id: str
    at: datetime
    prompt: str
    answer: str
    status: str
    thinking: str = ""
    tools: list[dict[str, Any]] = field(default_factory=list)  # from the turn's steps
    notices: list[str] = field(default_factory=list)  # what the turn told the user (cut off, limit, ...)
    telemetry: dict[str, Any] = field(default_factory=dict)


@dataclass
class RecordData:
    turns: dict[str, list[AgentTurn]] = field(default_factory=dict)  # job id -> turns
    calls: dict[str, list[ToolCallLog]] = field(default_factory=dict)  # job id -> logged tool calls
    shown_prompts: dict[str, str] = field(default_factory=dict)  # while rendering: system prompt -> where


# --- collecting ---------------------------------------------------------------------------


def collect(db_path: str | Path, execution_id: str) -> RecordData:
    """The run's agent turns and tool calls. Synchronous: call it in a worker thread."""
    data = RecordData()
    db = get_session_by_path(db_path)
    try:
        # The run id sits in each turn's telemetry; LIKE narrows, json decides
        rows = db.scalars(
            select(SessionTurn).where(SessionTurn.telemetry_json.like(f"%{execution_id}%"))
            .options(selectinload(SessionTurn.messages)).order_by(SessionTurn.id)
        ).all()
        for row in rows:
            telemetry = row.telemetry or {}
            if telemetry.get("flow_exec_id") != execution_id or not telemetry.get("job_id"):
                continue
            turn = _agent_turn(row, telemetry)
            data.turns.setdefault(turn.job_id, []).append(turn)
        for call in db.scalars(
            select(ToolCallLog).where(ToolCallLog.flow_exec_id == execution_id).order_by(ToolCallLog.id)
        ).all():
            data.calls.setdefault(call.job_id or "", []).append(call)
    finally:
        db.close()
    return data


def _agent_turn(row: SessionTurn, telemetry: dict[str, Any]) -> AgentTurn:
    turn = AgentTurn(job_id=telemetry["job_id"], session_id=row.session_id, at=row.created_at,
                     prompt="", answer="", status="completed", telemetry=telemetry)
    for message in row.messages:
        if message.role == "user":
            turn.prompt = message.content or ""
        elif message.role == "assistant":
            turn.status = message.status or "completed"
            try:
                steps = [s for s in json.loads(message.steps_json or "[]") if isinstance(s, dict)]
            except ValueError:
                steps = []
            turn.thinking = "\n".join(str(s.get("content", "")) for s in steps if s.get("type") == "thinking")
            turn.tools = [s for s in steps if s.get("type") == "tool"]
            turn.notices = [str(s.get("content", "")) for s in steps if s.get("type") == "notice"]
            turn.answer = message.content or next(
                (str(s.get("content", "")) for s in reversed(steps) if s.get("type") in ("content", "text")), "")
    return turn


# --- rendering ----------------------------------------------------------------------------


def _local(moment: datetime | None) -> str:
    if not moment:
        return "–"
    if moment.tzinfo is None:
        # SQLite gives the tool call log's UTC times back without their zone;
        # astimezone() would take them as local time (an hour early in CET)
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone().strftime("%Y-%m-%d %H:%M:%S")


def _seconds(value: float | None) -> str:
    if value is None:
        return "–"
    return f"{value:.1f} s" if value < 60 else f"{int(value // 60)} min {int(value % 60):02d} s"


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + f"\n… ({len(text) - limit:,} more characters)"


def _block(value: Any, limit: int = VALUE_CHARS) -> str:
    """A value as a fenced block, the fence longer than any backtick run in it."""
    if isinstance(value, str):
        text, lang = value, "text"
    else:
        text, lang = json.dumps(value, ensure_ascii=False, indent=2, default=str), "json"
    text = _cut(text, limit)
    longest = max((len(m) for m in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}{lang}\n{text}\n{fence}"


def _cell(value: Any, limit: int = 120) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    text = " ".join(text.split()).replace("|", "\\|")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _tool_table(calls: list[ToolCallLog]) -> list[str]:
    lines = ["| Time | Tool | Arguments | Approval | Ran | Result |", "|---|---|---|---|---|---|"]
    for call in calls:
        ran = "error" if call.is_error else ("yes" if call.executed else "no")
        lines.append(f"| {_local(call.started_at)} | `{call.tool}` | {_cell(call.args_json)} | "
                     f"{call.approval or 'not needed'} | {ran} | {_cell(call.result or '', TOOL_RESULT_CHARS)} |")
    return lines


# Said instead of the system prompt when the project does not keep them
PROMPT_NOT_KEPT = ("the system prompt an agent was sent (its agent file and skill summaries as they were "
                   "then): set RECORD_SYSTEM_PROMPTS=true in the project's .env to keep it")


def _agent_section(turn: AgentTurn, calls: list[ToolCallLog], shown: dict[str, str] | None = None) -> list[str]:
    """`shown`: system prompts already in the record (text -> where), so a
    prompt the same for every step of a loop is written out once."""
    telemetry = turn.telemetry
    phases = telemetry.get("phases") or []
    prompt_tokens = sum(int(p.get("prompt_tokens") or 0) for p in phases)
    eval_tokens = sum(int(p.get("eval_tokens") or 0) for p in phases)
    options = telemetry.get("options") or {}
    facts = [f"model `{telemetry.get('model') or '?'}`", f"agent `{telemetry.get('agent_id') or '?'}`"]
    if telemetry.get("task_id"):
        facts.append(f"task `{telemetry['task_id']}`")
    facts += [f"{len(phases)} model call(s)", f"{prompt_tokens:,} tokens in, {eval_tokens:,} out",
              f"session `{turn.session_id}`"]
    lines = ["- Agent: " + ", ".join(facts)]
    if speed := _speed(phases, prompt_tokens, eval_tokens):
        lines.append(f"- Speed: {speed}")
    if options:
        lines.append(f"- Options: {_cell(options, 300)}")
    if turn.status != "completed":
        lines.append(f"- Turn status: **{turn.status}**")
    lines += [f"- **Notice:** {text}" for text in turn.notices]
    system_prompt = telemetry.get("system_prompt")
    if system_prompt:
        shown = {} if shown is None else shown
        if system_prompt in shown:
            lines += ["", f"System prompt: the same as at {shown[system_prompt]}."]
        else:
            shown[system_prompt] = f"`{turn.job_id}`"
            lines += ["", "System prompt (as sent):", "", _block(system_prompt, 10 * PROMPT_CHARS)]
    lines += ["", "Instruction (as the agent got it, after the system prompt):", "", _block(turn.prompt, PROMPT_CHARS)]
    if turn.thinking:
        lines += ["", "Thinking:", "", _block(turn.thinking, THINKING_CHARS)]
    if calls:
        lines += ["", "Tool calls (from the tool call log):", "", *_tool_table(calls)]
    elif turn.tools:
        lines += ["", "Tool calls (from the session history):", ""]
        lines += [f"- `{t.get('name', '?')}` {_cell(t.get('args') or {}, 200)} → {_cell(t.get('result', ''), 200)}"
                  for t in turn.tools]
    lines += ["", "Answer:", "", _block(turn.answer or "(none)")]
    return lines


def _speed(phases: list[dict[str, Any]], prompt_tokens: int, eval_tokens: int) -> str:
    """Tokens per second of reading (prefill) and writing: the same tokens
    taking ten times as long is the machine, not the flow (another run on
    the same model, a model pushed to the CPU). Empty for a cloud model,
    which reports no durations."""
    prefill = sum(float(p.get("gpu_prefill_sec") or 0) for p in phases)
    generate = sum(float(p.get("gpu_eval_sec") or 0) for p in phases)
    load = sum(float(p.get("gpu_load_sec") or 0) for p in phases)
    parts = []
    if prefill > 0 and prompt_tokens:
        parts.append(f"prefill {prompt_tokens / prefill:,.0f} tokens/s ({prefill:.1f} s)")
    if generate > 0 and eval_tokens:
        parts.append(f"generation {eval_tokens / generate:,.1f} tokens/s ({generate:.1f} s)")
    if parts and load > 0.5:
        parts.append(f"model load {load:.1f} s")
    return ", ".join(parts)


def _decision_section(result: Any) -> list[str]:
    if not isinstance(result, dict):
        return []
    def number(value: Any) -> str:
        return f"{value:.2f}" if isinstance(value, (int, float)) and not isinstance(value, bool) else "–"

    lines = ["| Question | Answer | Probability | Confidence |", "|---|---|---|---|"]
    for name, answer in result.items():
        if not isinstance(answer, dict):
            continue
        given = answer.get("choice", answer.get("level", answer.get("yes")))
        if isinstance(answer.get("score"), (int, float)):
            given = f"{_cell(given)} (score {answer['score']:.2f})"
        lines.append(f"| {name} | {_cell(given)} | {number(answer.get('probability'))} | "
                     f"{number(answer.get('confidence'))} |")
    return lines


def _step_section(state: StepRunState, data: RecordData, number: int) -> list[str]:
    head = f"### {number}. `{state.path}` · {state.step_type} · {state.status.value}"
    if state.duration is not None:
        head += f" · {_seconds(state.duration)}"
    lines = [head, ""]
    timing = f"- Started {_local(state.started_at)}, ended {_local(state.finished_at)}"
    if state.attempt > 1:
        timing += f", attempt {state.attempt}"
    lines.append(timing)
    if state.error:
        lines.append(f"- **Error:** {_cell(state.error, 1000)}")

    if state.step_type == "hitl":
        request = state.request or {}
        if request.get("message"):
            lines += ["", "What the person saw:", "", _block(str(request["message"]))]
        if request.get("show") is not None:
            lines += ["", "Shown with it:", "", _block(request["show"])]
        if state.result is not None:
            lines += ["", f"The answer ({_local(state.finished_at)}):", "", _block(state.result)]
        return lines

    inputs = {k: v for k, v in (state.inputs or {}).items()}
    if inputs:
        lines += ["", "Inputs:", "", _block(inputs)]
    turns = data.turns.get(state.job_id or "", [])
    if state.step_type == "agent" and turns:
        lines.append("")
        lines += _agent_section(turns[-1], data.calls.get(state.job_id or "", []), data.shown_prompts)
    elif state.step_type == "decision":
        table = _decision_section(state.result)
        if table:
            lines += ["", "Answers:", "", *table]
    elif state.step_type == "tool":
        # The tool step's calls are logged under '<run>/<path>'
        own = [c for job, calls in data.calls.items() if job.endswith(f"/{state.path}") for c in calls]
        if own:
            lines += ["", *_tool_table(own)]
    if state.result is not None and state.step_type not in ("condition", "loop", "flow"):
        lines += ["", "Result:", "", _block(state.result)]
    elif state.result is not None and state.step_type == "flow":
        lines += ["", "Result of the sub-flow:", "", _block(state.result)]
    return lines


def render(run: FlowRunState, flow_name: str, data: RecordData) -> str:
    duration = (run.updated_at - run.created_at).total_seconds()
    lines = [
        f"# Run record: {flow_name}",
        "",
        "| | |",
        "|---|---|",
        f"| Flow | {_cell(flow_name)} (`{run.flow_id}`) |",
        f"| Run | `{run.execution_id}` |",
        f"| Status | **{run.status.value}** |",
        f"| Started | {_local(run.created_at)} |",
        f"| Last change | {_local(run.updated_at)} ({_seconds(duration)}) |",
        f"| Session | `{run.session_id}` |",
    ]
    if run.chain:
        lines.append(f"| Started after | {', '.join(f'`{c}`' for c in run.chain)} |")
    if run.notify_session_id:
        lines.append(f"| Started from the chat | session `{run.notify_session_id}` |")
    lines.append(f"| Record made | {_local(datetime.now().astimezone())} |")
    if run.error:
        lines += ["", f"**Error:** {_cell(run.error, 2000)}"]

    agent_steps = [s for s in run.steps.values() if s.step_type == "agent"]
    models = sorted({s.model for s in agent_steps if s.model})
    all_calls = [c for calls in data.calls.values() for c in calls]
    approvals = [c for c in all_calls if c.approval]
    lines += ["", "## Summary", "",
              f"- {len(run.steps)} step(s), {len(agent_steps)} agent call(s)"
              + (f" with {', '.join(f'`{m}`' for m in models)}" if models else ""),
              f"- {len(all_calls)} tool call(s), {len(approvals)} with an approval decision"]
    reviews = [s for s in run.steps.values() if s.step_type == "hitl" and s.result is not None]
    if reviews:
        lines.append(f"- {len(reviews)} answer(s) of a person")

    lines += ["", "## Inputs", "", _block(run.inputs)]
    lines += ["", "## Steps", ""]
    for number, state in enumerate(run.steps.values(), 1):
        lines += _step_section(state, data, number)
        lines.append("")

    lines += ["## Result", ""]
    if run.output is not None:
        lines += [f"From: `{run.output_from or '?'}`", "", _block(run.output, 10 * VALUE_CHARS)]
    elif run.output_error:
        lines.append(f"The flow's result could not be evaluated: {run.output_error}")
    else:
        lines.append("No result (yet).")

    # Agent calls of the run that no step names (an earlier attempt, a sub-agent)
    step_jobs = {s.job_id for s in run.steps.values() if s.job_id}
    other = [t for job, turns in data.turns.items() if job not in step_jobs for t in turns]
    if other:
        lines += ["", "## Further agent calls", "",
                  "Not the last attempt of a step, or a sub-agent:", ""]
        for turn in other:
            lines += [f"### `{turn.job_id}` · {_local(turn.at)}", ""]
            lines += _agent_section(turn, data.calls.get(turn.job_id, []), data.shown_prompts)
            lines.append("")

    lines += ["", "## Not in this record", "",
              "VAF does not keep these yet, so this record cannot show them:", ""]
    kept = any(t.telemetry.get("system_prompt") for turns in data.turns.values() for t in turns)
    lines += [f"- {item}" for item in NOT_RECORDED + ([] if kept else [PROMPT_NOT_KEPT])]
    return "\n".join(lines) + "\n"


# --- writing ------------------------------------------------------------------------------


def file_name(run: FlowRunState) -> str:
    return f"run_record_{run.execution_id[:8]}.md"


def write(project: ProjectContext, run: FlowRunState, flow_name: str) -> tuple[str, Path]:
    """Builds the record and writes it into the run's work folder (replacing
    an older one of the same run). Synchronous: call it in a worker thread."""
    markdown = render(run, flow_name, collect(project.db_path, run.execution_id))
    path = session_dir(project, run.session_id, create=True) / file_name(run)
    path.write_text(markdown, encoding="utf-8")
    return markdown, path
