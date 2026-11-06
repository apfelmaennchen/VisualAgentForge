"""
Visual Agent Forge - Builder Bench
==================================
`vaf bench-build`: the same flow requests built with *Build a flow*, each
model as `vaf_builder`, in a copy of the project template. What it
measures is what a person sees in the builder panel: how many rounds,
the errors each check found, whether the trial ran, the minutes; and
what came out (the flow file and the run record of every build, next to
the report). Unattended: a set of builds takes hours on a local model.

A build does not run the flow it made: that would need the person's
reviews (and sending, adding to knowledge). Whether a flow is good is for
a person to read in its file; the check, the trial and the rounds say
whether the model got there.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import datetime
import json
import re
import shutil
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

from visual_agent_forge.backend.core.frontmatter import read_frontmatter
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services import model_bench
from visual_agent_forge.config import settings

BUILD_FLOW = "vaf_build_flow"
BUILDER = "vaf_builder"
REVIEWER = "vaf_flow_reviewer"


@dataclass
class BuildTask:
    id: str
    title: str
    request: str
    example_inputs: str
    # Files the trial reads, written into the work folder first
    files: dict[str, str] = field(default_factory=dict)
    # Template files that would give the answer away (an example flow made
    # from the same request): removed from the bench's project copy, so the
    # builder writes them and does not copy them from its building blocks
    hide: list[str] = field(default_factory=list)


INVOICES = """invoice,customer,email,amount,due,paid
R-101,Bäckerei Krume,info@krume.example,240.00,2026-09-15,no
R-102,Bäckerei Krume,info@krume.example,95.50,2026-10-01,no
R-103,Gärtnerei Grün,kontakt@gruen.example,1200.00,2026-10-20,yes
R-104,Studio Licht,mail@licht.example,480.00,2026-09-30,no
R-105,Gärtnerei Grün,kontakt@gruen.example,310.00,2099-01-31,no
R-106,Studio Licht,mail@licht.example,75.00,2026-08-31,yes
"""

# A team meeting, made up for the bench, with what a builder must handle
# without being told: one task said three ways, tasks nobody takes on, a
# date only today's date resolves ("bis nächsten Freitag"), a person with
# tasks in several parts, and things that are no task (done, undecided)
MEETING = (Path(__file__).parent / "bench_data" / "besprechung.txt").read_text(encoding="utf-8")
# The same kind of meeting, five people and about 3,900 words, the traps
# spread over all of it, and more: a task handed to someone else, a date
# corrected and then said wrong in the summary, an open task someone takes
# on at the end, a task for everyone, two similar tasks that are two, and
# tasks the summary leaves out
MEETING_LONG = (Path(__file__).parent / "bench_data" / "besprechung_lang.txt").read_text(encoding="utf-8")

TASKS = {
    "sources": BuildTask(
        id="sources",
        title="Collect sources (search, read, rate, review, knowledge_add)",
        request=(
            'Ein Flow "Collect sources": frei lesbare, inhaltsstarke Artikel zu einem Thema finden, prüfen und '
            "nach meiner Auswahl in Knowledge aufnehmen.\n\n"
            "Inputs: topic (das Thema), queries (list: Suchanfragen, eine pro Zeile), folder (Zielordner in "
            'knowledge/, Default "quellen").\n\n'
            "Ablauf:\n"
            "1. Ein Loop über queries: websearch mit query und max_results 8.\n"
            "2. Ein Script fasst alle Treffer zusammen und entfernt doppelte URLs.\n"
            "3. Ein Loop über die Treffer: scrape_website mit url und max_chars 8000. on_error: collect, denn "
            "Paywalls und tote Links scheitern hier.\n"
            "4. Ein Script verbindet Treffer und gelesenen Text und sortiert aus, was gescheitert ist oder weniger "
            "als 2000 Zeichen hat (Abstract- und Landing-Pages).\n"
            "5. Ein Loop über die übrigen: ein Agent ohne Tools bewertet jeden Text zum Thema. Antwort als JSON: "
            "useful (true/false), kind (article, paper, landing, other), title, reason (ein Satz).\n"
            "6. Ein Review-Schritt zeigt mir eine Tabelle (Titel, URL, kind, reason) und ein Formularfeld keep vom "
            "Typ list, vorbelegt mit den URLs der nützlichen Quellen, eine pro Zeile. Ich lösche, was ich nicht will.\n"
            "7. Ein Loop über keep: knowledge_add mit source = URL und folder = inputs.folder, approve: true (der "
            "Review davor zeigt, was aufgenommen wird)."
        ),
        example_inputs=(
            "topic: Berufung (Calling), Job Crafting und Arbeitswerte\n"
            'queries: ["calling career job open access full text", "job crafting calling frontiersin", '
            '"generational differences work values open access"]\n'
            "folder: quellen/berufung"
        ),
        hide=["flows/collect_sources.md", "agents/source_rater.md", "tasks/rate_source.md"],
    ),
    "reminders": BuildTask(
        id="reminders",
        title="Payment reminders (CSV, a script, a review, one draft per customer)",
        request=(
            "Ein Flow für Zahlungserinnerungen: Aus einer CSV-Datei mit Rechnungen die überfälligen und noch nicht "
            "bezahlten finden (Fälligkeit vor heute), mir die Liste zur Prüfung zeigen, und nach meinem OK pro "
            "Kunde eine freundliche Zahlungserinnerung entwerfen: eine pro Kunde, mit all seinen offenen "
            "Rechnungen darin, nicht eine pro Rechnung. Nur Entwürfe, nichts senden.\n\n"
            "Die CSV sieht so aus:\n"
            "invoice,customer,email,amount,due,paid\n"
            "R-101,Bäckerei Krume,info@krume.example,240.00,2026-09-15,no"
        ),
        example_inputs="file: invoices.csv",
        files={"invoices.csv": INVOICES},
    ),
    "minutes": BuildTask(
        id="minutes",
        title="Tasks from meeting minutes (parts, merge, a review that edits, a draft per person)",
        request=(
            "Ein Flow für Besprechungen: Aus einem Transkript (Textdatei im Arbeitsordner, kann lang sein) alle "
            "Aufgaben herausziehen, also wer, was und bis wann. Lange Transkripte in Abschnitten verarbeiten, nicht "
            "am Stück. Dieselbe Aufgabe, die in mehreren Abschnitten vorkommt, nur einmal aufführen. Mir die Liste "
            "zur Prüfung zeigen; ich korrigiere Verantwortliche und Termine oder lösche Einträge. Danach pro Person "
            "einen kurzen Mail-Entwurf mit genau ihren Aufgaben, wie ich sie freigegeben habe. Aufgaben ohne "
            "Verantwortlichen kommen in eine eigene Liste \"offen\" und bekommen keine Mail. Nichts senden. Am Ende "
            "ein Überblick: Aufgaben pro Person, die offenen, die Entwürfe."
        ),
        example_inputs="file: besprechung.txt",
        files={"besprechung.txt": MEETING},
    ),
    "minutes_long": BuildTask(
        id="minutes_long",
        title="Tasks from a long meeting (the minutes request, about 3,900 words, more traps)",
        request=(
            "Ein Flow für Besprechungen: Aus einem Transkript (Textdatei im Arbeitsordner, kann lang sein) alle "
            "Aufgaben herausziehen, also wer, was und bis wann. Lange Transkripte in Abschnitten verarbeiten, nicht "
            "am Stück. Dieselbe Aufgabe, die in mehreren Abschnitten vorkommt, nur einmal aufführen. Mir die Liste "
            "zur Prüfung zeigen; ich korrigiere Verantwortliche und Termine oder lösche Einträge. Danach pro Person "
            "einen kurzen Mail-Entwurf mit genau ihren Aufgaben, wie ich sie freigegeben habe. Aufgaben ohne "
            "Verantwortlichen kommen in eine eigene Liste \"offen\" und bekommen keine Mail. Nichts senden. Am Ende "
            "ein Überblick: Aufgaben pro Person, die offenen, die Entwürfe."
        ),
        example_inputs="file: besprechung_lang.txt",
        files={"besprechung_lang.txt": MEETING_LONG},
    ),
}


@dataclass
class Round:
    step: str  # draft, correction_1, ...
    seconds: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    context_share: float | None = None
    errors: int | None = None  # of the check after it
    warnings: int | None = None


@dataclass
class BuildResult:
    model: str
    task: str
    status: str = ""
    error: str | None = None
    minutes: float = 0.0
    rounds: list[Round] = field(default_factory=list)
    trial: str = ""
    steps: int = 0  # top-level and nested steps of the outline
    review_concerns: int | None = None
    flow_file: str | None = None
    record_file: str | None = None


@dataclass
class BuildBench:
    started: str
    ollama_version: str
    system: str
    note: str
    reviewer: str | None = None
    results: list[BuildResult] = field(default_factory=list)
    path: Path | None = None

    def to_json(self) -> dict[str, Any]:
        data = asdict(self)
        data["path"] = str(self.path) if self.path else None
        return data


def task_ids(value: str | None) -> list[str]:
    """The tasks named (default: all); ValueError names the ones there are."""
    wanted = [t.strip() for t in (value or "").split(",") if t.strip()] or list(TASKS)
    unknown = [t for t in wanted if t not in TASKS]
    if unknown:
        raise ValueError(f"No build task {', '.join(unknown)}. Tasks: {', '.join(TASKS)}")
    return wanted


def write_builtin_agent(project: ProjectContext, agent: str, model: str, options: dict[str, Any]) -> None:
    """A project copy of a built-in agent with another model: it replaces
    the built-in one in this (throwaway) project."""
    from visual_agent_forge.backend.core import agent_loader

    frontmatter, body = read_frontmatter(agent_loader.BUILTIN_AGENTS_DIR / f"{agent}.md")
    frontmatter["model"] = model
    frontmatter["options"] = {**(frontmatter.get("options") or {}), **options}
    text = yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True)
    (Path(project.agents_dir) / f"{agent}.md").write_text(f"---\n{text}---\n{body.strip()}\n", encoding="utf-8")


def rounds_of(run: Any) -> list[Round]:
    """Draft and corrections, each with the check after it, in order."""
    by_id = {state.step_id: state for state in run.steps.values()}
    rounds = []
    for step, check in (("draft", "check_1"), ("correction_1", "check_2"), ("correction_2", "check_3")):
        state = by_id.get(step)
        if state is None:
            break
        entry = Round(step=step)
        if state.started_at and state.finished_at:
            entry.seconds = (state.finished_at - state.started_at).total_seconds()
        if state.telemetry:
            entry.tokens_in, entry.tokens_out = state.telemetry.tokens_in, state.telemetry.tokens_out
            entry.context_share = state.telemetry.context_share
        checked = by_id.get(check)
        if checked is not None and isinstance(checked.result, dict):
            entry.errors, entry.warnings = checked.result.get("errors"), checked.result.get("warnings")
        rounds.append(entry)
    return rounds


def _last_check(run: Any) -> dict[str, Any]:
    by_id = {state.step_id: state for state in run.steps.values()}
    for check in ("check_3", "check_2", "check_1"):
        state = by_id.get(check)
        if state is not None and isinstance(state.result, dict):
            return state.result
    return {}


def _concerns(run: Any) -> int | None:
    review = next((s for s in run.steps.values() if s.step_id == "design_review"), None)
    if review is None or not isinstance(review.result, dict):
        return None
    return sum(1 for a in review.result.get("answers") or [] if isinstance(a, dict) and a.get("verdict") == "concern")


async def build_one(project: ProjectContext, model: str, task: BuildTask, review: bool, out: Path,
                    progress: Callable[[str], None] | None = None, executor: Any = None) -> BuildResult:
    from visual_agent_forge.backend.services.flows.flow_run_manager import FlowRunManager
    from visual_agent_forge.schemas.flow_runs import FlowRunRequest

    result = BuildResult(model=model, task=task.id)
    manager = FlowRunManager(executor=executor)
    inputs = {"request": task.request, "example_inputs": task.example_inputs, "design_review": review}
    try:
        run = await manager.start(project, BUILD_FLOW, FlowRunRequest(inputs=inputs))
        await manager.wait(run.execution_id)
        run = await manager.get(project, run.execution_id)
    except Exception as err:  # Ollama gone, a model that does not load: the next build still runs
        result.status, result.error = "failed", str(err)
        return result
    result.status, result.error = run.status.value, run.error
    if run.created_at and run.updated_at:
        result.minutes = (run.updated_at - run.created_at).total_seconds() / 60
    result.rounds = rounds_of(run)
    last = _last_check(run)
    result.trial = str(last.get("trial") or "")
    result.steps = len(last.get("outline") or [])
    result.review_concerns = _concerns(run)
    stem = f"{_safe(model)}_{task.id}"
    if last.get("answer"):
        flow_path = out / f"{stem}.md"
        flow_path.write_text(str(last["answer"]), encoding="utf-8")
        result.flow_file = flow_path.name
    try:
        markdown, _ = await manager.record(project, run.execution_id)
        record_path = out / f"{stem}_run_record.md"
        record_path.write_text(markdown, encoding="utf-8")
        result.record_file = record_path.name
    except Exception as err:
        if progress:
            progress(f"no run record for {model} / {task.id}: {err}")
    return result


def _safe(name: str) -> str:
    return "".join(c if c.isalnum() or c in "-._" else "_" for c in name)


async def run(models: list[str], folder: Path, out: Path, tasks: list[str], reviewer: str | None = None,
              options: dict[str, Any] | None = None, note: str = "",
              progress: Callable[[str], None] | None = None, executor: Any = None) -> BuildBench:
    """Every task with every model as vaf_builder (and `reviewer` as
    vaf_flow_reviewer: a design review in each build). Between models the
    last one is unloaded, so the next one has the memory."""
    project = model_bench.make_project(folder)
    workbench = Path(project.workbench_dir)
    for task in (TASKS[t] for t in tasks):
        for name, text in task.files.items():
            (workbench / name).write_text(text, encoding="utf-8")
        for name in task.hide:
            (Path(project.path) / name).unlink(missing_ok=True)
    if reviewer:
        write_builtin_agent(project, REVIEWER, reviewer, options or {})
    out.mkdir(parents=True, exist_ok=True)
    with model_bench.ollama_client() as client:
        bench = BuildBench(started=datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                           ollama_version=model_bench.ollama_version(client), system=model_bench.system_line(),
                           note=note, reviewer=reviewer)
        for model in models:
            write_builtin_agent(project, BUILDER, model, options or {})
            for task_id in tasks:
                if progress:
                    progress(f"{model}: {TASKS[task_id].title}")
                bench.results.append(await build_one(project, model, TASKS[task_id], bool(reviewer), out, progress,
                                                     executor))
            model_bench.unload(client, model)
    return bench


def trial_failed(line: str) -> bool:
    """A step of the trial failed ("step 'pick' failed"); failures a loop
    collects ("failed and kept as error entries") are the flow working."""
    return bool(re.search(r"step '[^']+' failed", line))


def _round_errors(result: BuildResult) -> str:
    return " → ".join("?" if r.errors is None else str(r.errors) for r in result.rounds) or "–"


def markdown(bench: BuildBench) -> str:
    lines = [f"# vaf bench-build, {bench.started}", "",
             f"{bench.system}; Ollama {bench.ollama_version}" + (f"; {bench.note}" if bench.note else ""), "",
             "Each model as vaf_builder builds each request with *Build a flow* (draft, check with a trial on "
             "the example inputs, up to two corrections)"
             + (f"; design review by {bench.reviewer}" if bench.reviewer else "") + ".", "",
             "| Model | Request | Status | Minutes | Errors per check | Last check | Trial | Steps"
             + (" | Concerns" if bench.reviewer else "") + " |",
             "|---|---|---|---|---|---|---|---" + ("|---" if bench.reviewer else "") + "|"]
    for r in bench.results:
        last = r.rounds[-1] if r.rounds else None
        verdict = "–" if last is None or last.errors is None else ("✔ 0 errors" if last.errors == 0
                                                                   else f"✘ {last.errors} error(s)")
        trial = "–" if not r.trial else ("✘ failed" if trial_failed(r.trial) else "✔ ran")
        row = (f"| {r.model} | {r.task} | {r.status}{' (' + r.error[:60] + ')' if r.error and r.status != 'completed' else ''} "
               f"| {r.minutes:.1f} | {_round_errors(r)} | {verdict} | {trial} | {r.steps or '–'}")
        if bench.reviewer:
            row += f" | {'–' if r.review_concerns is None else r.review_concerns}"
        lines.append(row + " |")
    lines += ["", "Rounds (seconds · tokens in / out · fullest context):", ""]
    for r in bench.results:
        parts = [f"{x.step} {x.seconds:.0f} s · {x.tokens_in:,} / {x.tokens_out:,}"
                 + (f" · {x.context_share:.0%}" if x.context_share is not None else "") for x in r.rounds]
        lines.append(f"- {r.model} / {r.task}: " + ("; ".join(parts) or "no rounds"))
    lines += ["", "Trial lines and files:", ""]
    for r in bench.results:
        files = ", ".join(f for f in (r.flow_file, r.record_file) if f)
        lines.append(f"- {r.model} / {r.task}: {r.trial or 'no trial'}" + (f" ({files})" if files else ""))
    return "\n".join(lines) + "\n"


def output_folder() -> Path:
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    return settings.DIR / settings.BENCH_DIRNAME / f"{stamp}_build"


def save(bench: BuildBench, out: Path) -> Path:
    bench.path = out / "report.md"
    bench.path.write_text(markdown(bench), encoding="utf-8")
    (out / "report.json").write_text(json.dumps(bench.to_json(), ensure_ascii=False, indent=2, default=str),
                                     encoding="utf-8")
    return bench.path


def discard(out: Path) -> None:
    shutil.rmtree(out, ignore_errors=True)
