"""
Visual Agent Forge - Flow Bench
===============================
`vaf bench-flow`: one flow, the bench's meeting transcripts, each model
in every agent step. `vaf bench` measures two chat prompts; a flow asks
something else of a model: one step that judges (a whole transcript, the
tasks merged, corrections and hand-overs followed) and many short ones
(a mail per person). The flow is a fixed one of the bench
(bench_data/minutes_flow/), so runs on different days and computers
compare; the review is answered with the list as it stands, as a person
who changes nothing; nothing is sent. The list is counted against the
transcript's key (meeting_score.py).

Runs alternate between the models (model A, model B, model A again), so a
slow moment of the computer does not fall on one model only; each run
starts cold.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import datetime
import json
import shutil
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

from visual_agent_forge.backend.core.frontmatter import read_frontmatter
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services import meeting_score, model_bench
from visual_agent_forge.config import settings
from visual_agent_forge.schemas.flows import form_default_text

FLOW = "bench_minutes"
FLOW_DIR = Path(__file__).parent / "bench_data" / "minutes_flow"
AGENTS = ("meeting_extractor", "meeting_mailer")
JUDGING_STEP = "extract"
# The agent whose thinking `--option think=…` does not change (see its file)
NO_THINKING = "meeting_mailer"
SHORT_STEP = "mail"
# A run that waits at more reviews than the flow has is a run gone wrong
MAX_REVIEWS = 3


@dataclass
class StepTimes:
    seconds: float = 0.0
    calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    model_seconds: float = 0.0
    load_seconds: float = 0.0

    @property
    def writing(self) -> float | None:
        """Tokens a second over the model's own time (reading included)."""
        return self.tokens_out / self.model_seconds if self.model_seconds else None


@dataclass
class FlowResult:
    model: str
    transcript: str
    run: int
    status: str = ""
    error: str | None = None
    seconds: float = 0.0
    extract: StepTimes = field(default_factory=StepTimes)
    mails: StepTimes = field(default_factory=StepTimes)
    drafted: int = 0
    people: int = 0
    tasks: list[Any] = field(default_factory=list)
    score: meeting_score.Score | None = None
    record_file: str | None = None


@dataclass
class FlowBench:
    started: str
    ollama_version: str
    system: str
    note: str
    options: dict[str, Any] = field(default_factory=dict)
    # model -> agent -> the options its agent file had in the runs
    agents: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)
    results: list[FlowResult] = field(default_factory=list)
    path: Path | None = None

    def to_json(self) -> dict[str, Any]:
        data = asdict(self)
        data["path"] = str(self.path) if self.path else None
        return data


def install_flow(project: ProjectContext) -> None:
    """The bench's flow, agents and tasks into the (throwaway) project."""
    for source in FLOW_DIR.rglob("*.md"):
        target = Path(project.path) / source.relative_to(FLOW_DIR)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)


def set_model(project: ProjectContext, model: str, options: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Every agent of the flow on `model`, with the options given over the
    agent's own (the mailer keeps its `think: false`); the options each
    agent got, for the report."""
    used = {}
    for agent in AGENTS:
        path = Path(project.agents_dir) / f"{agent}.md"
        frontmatter, body = read_frontmatter(FLOW_DIR / "agents" / f"{agent}.md")
        given = {k: v for k, v in options.items() if not (agent == NO_THINKING and k == "think")}
        frontmatter["model"] = model
        frontmatter["options"] = {**(frontmatter.get("options") or {}), **given}
        used[agent] = dict(frontmatter["options"])
        text = yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True)
        path.write_text(f"---\n{text}---\n{body.strip()}\n", encoding="utf-8")
    return used


def review_values(request: dict[str, Any] | None) -> dict[str, Any]:
    """The form as the person sees it, sent back unchanged."""
    values = {}
    for item in (request or {}).get("form") or []:
        default = item.get("default")
        if default is None and item.get("options"):
            default = item["options"][0]
        values[item["name"]] = form_default_text(str(item.get("type") or "text"), default) \
            if default is not None else None
    return {k: v for k, v in values.items() if v is not None}


def _times(run: Any, step_id: str) -> StepTimes:
    times = StepTimes()
    for state in run.steps.values():
        if state.step_id != step_id:
            continue
        if state.started_at and state.finished_at:
            times.seconds += (state.finished_at - state.started_at).total_seconds()
        if state.telemetry:
            t = state.telemetry
            times.calls += t.model_calls
            times.tokens_in += t.tokens_in
            times.tokens_out += t.tokens_out
            times.model_seconds += t.model_seconds
            times.load_seconds += t.load_seconds
    return times


def _result_of(run: Any, step_id: str) -> Any:
    return next((s.result for s in run.steps.values() if s.step_id == step_id), None)


async def run_one(project: ProjectContext, model: str, transcript: meeting_score.Transcript, number: int,
                  out: Path, progress: Callable[[str], None] | None = None, executor: Any = None) -> FlowResult:
    from visual_agent_forge.backend.services.flows.flow_run_manager import FlowRunManager
    from visual_agent_forge.schemas.flow_runs import FlowInputRequest, FlowRunRequest, FlowRunStatus

    result = FlowResult(model=model, transcript=transcript.name, run=number)
    manager = FlowRunManager(executor=executor)
    try:
        run = await manager.start(project, FLOW, FlowRunRequest(inputs={"transcript": transcript.text}))
        await manager.wait(run.execution_id)
        run = await manager.get(project, run.execution_id)
        for _ in range(MAX_REVIEWS):
            if run.status is not FlowRunStatus.AWAITING_INPUT:
                break
            path, state = next((p, s) for p, s in run.steps.items() if s.status.value == "awaiting_input")
            await manager.submit_input(project, run.execution_id,
                                       FlowInputRequest(path=path, values=review_values(state.request)))
            await manager.wait(run.execution_id)
            run = await manager.get(project, run.execution_id)
    except Exception as err:  # Ollama gone, a model that does not load: the next run still goes
        result.status, result.error = "failed", str(err)
        return result
    result.status, result.error = run.status.value, run.error
    if run.created_at and run.updated_at:
        result.seconds = (run.updated_at - run.created_at).total_seconds()
    result.extract, result.mails = _times(run, JUDGING_STEP), _times(run, SHORT_STEP)
    extracted = _result_of(run, JUDGING_STEP)
    tasks = extracted.get("tasks") if isinstance(extracted, dict) else None
    if isinstance(tasks, list):
        result.tasks = tasks
        result.score = meeting_score.score(transcript, tasks)
    grouped = _result_of(run, "grouped")
    result.people = len(grouped.get("people") or []) if isinstance(grouped, dict) else 0
    mails = _result_of(run, "mails")
    result.drafted = sum(1 for m in mails or [] if isinstance(m, dict) and m.get("body"))
    try:
        markdown_text, _ = await manager.record(project, run.execution_id)
        path = out / f"{_safe(model)}_{transcript.name}_{number}_run_record.md"
        path.write_text(markdown_text, encoding="utf-8")
        result.record_file = path.name
    except Exception as err:
        if progress:
            progress(f"no run record for {model} / {transcript.name}: {err}")
    return result


def _safe(name: str) -> str:
    return "".join(c if c.isalnum() or c in "-._" else "_" for c in name)


async def run(models: list[str], folder: Path, out: Path, transcripts: list[str], runs: int = 1,
              options: dict[str, Any] | None = None, note: str = "",
              progress: Callable[[str], None] | None = None, executor: Any = None) -> FlowBench:
    project = model_bench.make_project(folder)
    install_flow(project)
    out.mkdir(parents=True, exist_ok=True)
    known = meeting_score.transcripts()
    with model_bench.ollama_client() as client:
        bench = FlowBench(started=datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                          ollama_version=model_bench.ollama_version(client), system=model_bench.system_line(),
                          note=note, options=dict(options or {}))
        for number in range(1, runs + 1):
            for name in transcripts:
                for model in models:
                    for other in models:
                        model_bench.unload(client, other)  # a cold start, and the memory for this one
                    bench.agents[model] = set_model(project, model, options or {})
                    if progress:
                        progress(f"{model}: {name}, run {number}")
                    bench.results.append(await run_one(project, model, known[name], number, out, progress,
                                                       executor))
        for model in models:
            model_bench.unload(client, model)
    return bench


def _rate(times: StepTimes) -> str:
    return f"{times.writing:.0f}" if times.writing else "–"


def _per_mail(result: FlowResult) -> str:
    return f"{result.mails.tokens_out / result.mails.calls:,.0f}" if result.mails.calls else "–"


def _options_line(options: dict[str, Any]) -> str:
    shown = ", ".join(f"{k} {v}" for k, v in options.items())
    if "think" not in options:
        # Not set: the model thinks as its own default says (gemma4:12b and
        # 26b at length), which the comparison then measures too
        shown += (", " if shown else "") + "think: the model's default"
    return shown


def markdown(bench: FlowBench) -> str:
    options = ", ".join(f"{k} {v}" for k, v in bench.options.items())
    lines = [f"# vaf bench-flow, {bench.started}", "",
             f"{bench.system}; Ollama {bench.ollama_version}" + (f"; {bench.note}" if bench.note else ""), "",
             "The bench's meeting flow with each model in every agent step: one call extracts the tasks of the "
             "whole transcript, the review is answered unchanged, a mail draft per person"
             + (f"; options: {options}" if options else "") + ". *Found*: tasks of the key in the list; "
             "*person*: of those with the right person; *dates*: of the found tasks with a deadline in the "
             "meeting, those with the right one; *wrong*: wrong person, wrong date, duplicates, no task; "
             "*out/mail*: tokens a mail draft took.",
             "", "| Model | Transcript | Run | Status | Total | Extract | Tokens out | tok/s | Mails | Out/mail "
             "| Found | Person | Dates | Traps | Wrong |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in bench.results:
        s = r.score
        found = f"{s.found} of {s.total}" if s else "–"
        person = str(s.right_person) if s else "–"
        traps = f"{sum(ok for _, ok in s.traps)} of {len(s.traps)}" if s else "–"
        dates = f"{s.dated} of {s.dated_total}" if s else "–"
        wrong = str(len(s.wrong_person) + len(s.wrong_date) + len(s.duplicates) + len(s.no_tasks)) if s else "–"
        status = r.status + (f" ({r.error[:60]})" if r.error and r.status != "completed" else "")
        lines.append(f"| {r.model} | {r.transcript} | {r.run} | {status} | {r.seconds:.0f} s | "
                     f"{r.extract.seconds:.0f} s | {r.extract.tokens_out:,} | {_rate(r.extract)} | "
                     f"{r.drafted} of {r.people} in {r.mails.seconds:.0f} s | {_per_mail(r)} | {found} | {person} | "
                     f"{dates} | {traps} | {wrong} |")
    lines += ["", "Agents (the options their files had in the runs):", ""]
    for model, agents in bench.agents.items():
        lines.append(f"- {model}: " + "; ".join(f"{agent} {_options_line(opts)}" for agent, opts in agents.items()))
    lines += ["", "Per run: what the count found (read the unmatched lines yourself):", ""]
    for r in bench.results:
        s = r.score
        lines.append(f"## {r.model} · {r.transcript} · run {r.run}")
        if s is None:
            lines += ["", f"No task list ({r.status}{': ' + r.error if r.error else ''}).", ""]
            continue
        lines.append("")
        for label, items in (("Missed", s.missed), ("Wrong person", s.wrong_person), ("Wrong date", s.wrong_date),
                             ("Listed twice", s.duplicates), ("No task", s.no_tasks),
                             ("Matched no key", s.unmatched)):
            if items:
                lines.append(f"- {label}: " + "; ".join(items))
        failed = [what for what, ok in s.traps if not ok]
        lines.append("- Traps missed: " + ("; ".join(failed) if failed else "none"))
        if r.record_file:
            lines.append(f"- Run record: {r.record_file}")
        lines.append("")
    return "\n".join(lines)


def output_folder() -> Path:
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    return settings.DIR / settings.BENCH_DIRNAME / f"{stamp}_flow"


def save(bench: FlowBench, out: Path) -> Path:
    bench.path = out / "report.md"
    bench.path.write_text(markdown(bench), encoding="utf-8")
    (out / "report.json").write_text(json.dumps(bench.to_json(), ensure_ascii=False, indent=2, default=str),
                                     encoding="utf-8")
    return bench.path
