"""
Visual Agent Forge - Command Line (`vaf`)
=========================================
Runs flows and maintenance jobs without the UI, e.g. from cron, systemd
timers or the Windows Task Scheduler. Everything runs in this process with
the same engine and the same project database as the UI (SQLite in WAL
mode), so CLI runs show up in the UI's run history.

    vaf projects
    vaf flow list      [--project P]
    vaf flow check     <flow> [--project P] [--input k=v ...] [--inputs-file f.json]
    vaf flow run       <flow> [--project P] [--session S] [--input k=v ...]
                              [--inputs-file f.json] [--skip-checks] [--json]
    vaf flow runs      [<flow>] [--project P] [--status failed] [--limit 20]
    vaf knowledge reindex [--project P] [--folder F] [--force]
    vaf knowledge add     <url> [--project P] [--folder F]
    vaf knowledge eval    [--project P] [--file F] [--rerank] [--rerank-decision] [--keyword-weights W,W] [--rrf-k K,K]
                          [--reranker] [--rerank-candidates N]
                          [--json] [--no-save] [--init]
    vaf setup          [--yes] [--with-vision] [--with-decisions] [--models]
    vaf tools          [<tool>] [--markdown]
    vaf bench          [<model> ...] [--agent A,A] [--[no-]thinking-history] [--warm] [--num-ctx N] [--option k=v ...] [--note TEXT]
                       [--json] [--no-save]

Exit codes of `flow run` (for cron): 0 completed, 1 failed or cancelled,
2 not started (unknown flow, invalid inputs, check errors), 3 waiting for
input (continue in the UI), 4 the same flow is already running in this
session.

Tool approvals: nobody can approve from the UI (another process). In a
terminal the CLI asks; unattended (no terminal) sensitive tools are
rejected at once, unless the agent lists them in `auto_approve`.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from visual_agent_forge.backend.core.processes import pid_alive
from visual_agent_forge.config import settings
from visual_agent_forge.schemas.knowledge import WEB_FOLDER

EXIT_OK, EXIT_FAILED, EXIT_NOT_STARTED, EXIT_WAITING, EXIT_LOCKED = 0, 1, 2, 3, 4


class CliError(Exception):
    """A user error: printed without traceback, exit code 2."""


# --- projects ---------------------------------------------------------------------------


def _active_project_id() -> str | None:
    try:
        return json.loads(settings.PROJECT_KEYS_JSON.read_text(encoding="utf-8")).get("active")
    except (FileNotFoundError, ValueError):
        return None


def _registered_projects() -> list:
    from visual_agent_forge.backend.core.project_loader import registered_projects
    from visual_agent_forge.backend.core.vaf_exceptions import ProjectConfigError

    try:
        return registered_projects()
    except ProjectConfigError as err:
        raise CliError(str(err)) from err


def resolve_project(ref: str | None):
    """Project by slug or id; default: the UI's active project, or the only one."""
    from visual_agent_forge.backend.core.project_loader import context_of

    projects = _registered_projects()
    if not projects:
        raise CliError(f"No projects yet ({settings.PROJECTS_JSON}). Create one in the UI first.")
    if ref:
        info = next((p for p in projects if ref in (p.slug, p.id)), None)
        if info is None:
            raise CliError(f"Unknown project '{ref}'. Projects: {', '.join(p.slug for p in projects)}.")
    else:
        active = _active_project_id()
        info = next((p for p in projects if p.id == active), None)
        if info is None:
            if len(projects) > 1:
                raise CliError(
                    "Several projects: choose one with --project "
                    f"({', '.join(p.slug for p in projects)})."
                )
            info = projects[0]
    project = context_of(info)
    project.ensure_directories()
    return project


# --- inputs -----------------------------------------------------------------------------


def parse_inputs(pairs: list[str] | None, inputs_file: str | None) -> dict[str, Any]:
    """--inputs-file (a JSON object) first, then --input key=value pairs.
    A value starting with '[' or '{' is read as JSON; everything else is
    text (declared inputs are converted to their type when the run starts)."""
    inputs: dict[str, Any] = {}
    if inputs_file:
        try:
            data = json.loads(Path(inputs_file).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise CliError(f"Cannot read --inputs-file: {exc}") from exc
        if not isinstance(data, dict):
            raise CliError("--inputs-file must contain a JSON object, e.g. {\"topic\": \"...\"}.")
        inputs.update(data)
    for pair in pairs or []:
        key, sep, value = pair.partition("=")
        if not sep or not key.strip():
            raise CliError(f"--input needs key=value, got '{pair}'.")
        text = value.strip()
        if text[:1] in ("[", "{"):
            try:
                inputs[key.strip()] = json.loads(text)
                continue
            except ValueError:
                pass
        inputs[key.strip()] = value
    return inputs


# --- approvals without a UI ---------------------------------------------------------------


def install_approval_decider(interactive: bool) -> None:
    from visual_agent_forge.backend.services.approval_service import (
        ApprovalDecision,
        approval_registry,
    )

    def decide(tool: str, args: dict[str, Any], reason: str | None = None) -> ApprovalDecision:
        if not interactive:
            return ApprovalDecision(
                approved=False, status="rejected",
                comment="Unattended run (vaf CLI): nobody can approve. Run it in the UI, "
                "or add the tool to the agent's auto_approve.",
            )
        print(f"\n⚠️  Approval needed: {tool}", file=sys.stderr)
        if reason:
            print(f"   ({reason})", file=sys.stderr)
        for key, value in args.items():
            print(f"   {key}: {value}", file=sys.stderr)
        answer = input("   Approve? [y/N] ").strip().lower()
        approved = answer in ("y", "yes", "j", "ja")
        return ApprovalDecision(
            approved=approved, status="approved" if approved else "rejected",
            comment=None if approved else "Rejected in the terminal.",
        )

    approval_registry.decider = decide


# --- lock (one run per flow and session) -----------------------------------------------------


@contextmanager
def run_lock(project, flow_id: str, session_id: str | None) -> Iterator[None]:
    """Prevents overlapping cron runs of the same flow in the same session.
    Runs in a new session each time (no --session) never overlap."""
    if not session_id:
        yield
        return
    folder = Path(project.path) / settings.FORGE_DIRNAME / "locks"
    folder.mkdir(parents=True, exist_ok=True)
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in f"{flow_id}__{session_id}")
    lock = folder / f"{safe}.lock"
    for _ in range(2):
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            try:
                pid = int(lock.read_text().strip() or 0)
            except (OSError, ValueError):
                pid = 0
            if pid_alive(pid):
                raise LockedError(f"Flow '{flow_id}' is already running in session '{session_id}' (pid {pid}).")
            lock.unlink(missing_ok=True)  # stale lock of a crashed run
    else:
        raise LockedError(f"Cannot lock {lock}.")
    try:
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        yield
    finally:
        lock.unlink(missing_ok=True)


class LockedError(Exception):
    pass


# --- output ---------------------------------------------------------------------------------


def _short(value: Any, limit: int = 300) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def print_report(run) -> None:
    print(f"\nRun {run.execution_id} · flow {run.flow_id} · session {run.session_id}")
    print(f"Status: {run.status.value}" + (f" · {run.error}" if run.error else ""))
    for path, step in run.steps.items():
        indent = "  " * (path.count(".") + path.count("["))
        duration = f" ({step.duration:.1f}s)" if step.duration is not None else ""
        model = f" · {step.model}" if step.model else ""
        print(f"  {indent}{step.status.value:<15} {path}{model}{duration}")
        if step.error:
            print(f"  {indent}  error: {_short(step.error)}")
    if run.output_error:
        print(f"\nThe flow's output could not be evaluated: {run.output_error}")
    step_id = run.output_from if run.output_from is not None else run.default_output_step()
    output = run.output if run.output_from is not None else run.results.get(step_id) if step_id else None
    if output is not None:
        source = f"step '{step_id}'" if step_id in run.results else f"output: {step_id}"
        print(f"\nResult ({source}):\n{_short(output, 2000)}")


def print_problems(problems) -> None:
    for problem in problems:
        where = problem.step_id or "flow"
        field = f".{problem.field}" if problem.field else ""
        print(f"  {problem.severity:<7} {where}{field}: {problem.message}")


# --- commands --------------------------------------------------------------------------------


async def cmd_flow_run(args) -> int:
    from visual_agent_forge.backend.core.job_broadcaster import broadcaster
    from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderError
    from visual_agent_forge.backend.services.flows.flow_run_manager import (
        FlowCheckFailed,
        FlowInputInvalid,
        FlowRunManager,
        flow_channel,
    )
    from visual_agent_forge.schemas.flow_runs import (
        FlowRunRequest,
        FlowRunStatus,
        FlowStepEvent,
        FlowStopEvent,
    )

    project = resolve_project(args.project)
    install_approval_decider(interactive=sys.stdin.isatty() and not args.json)
    request = FlowRunRequest(
        session_id=args.session, inputs=parse_inputs(args.input, args.inputs_file),
        skip_checks=args.skip_checks,
    )
    manager = FlowRunManager()
    try:
        with run_lock(project, args.flow, args.session):
            try:
                run = await manager.start(project, args.flow, request)
            except FlowCheckFailed as exc:
                print(f"Flow '{args.flow}' was not started, the check found errors:", file=sys.stderr)
                print_problems(exc.problems)
                return EXIT_NOT_STARTED
            except (FlowInputInvalid, FlowLoaderError) as exc:
                print(f"Flow '{args.flow}' was not started: {exc}", file=sys.stderr)
                return EXIT_NOT_STARTED

            queue = broadcaster.subscribe(flow_channel(run.execution_id))
            if not args.json:
                print(f"▶ {args.flow} · run {run.execution_id} · session {run.session_id}")
            shown: dict[str, str] = {}  # path -> last printed status
            try:
                waiter = asyncio.create_task(manager.wait(run.execution_id))
                while not waiter.done() or not queue.empty():
                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=0.5)
                    except TimeoutError:
                        continue
                    if isinstance(event, FlowStepEvent) and not args.json:
                        step = event.step
                        status = step.status.value
                        if status in ("running", "completed", "failed", "awaiting_input") \
                                and shown.get(step.path) != status:
                            shown[step.path] = status
                            print(f"  {status:<15} {step.path}", flush=True)
                    elif isinstance(event, FlowStopEvent):
                        break
                await waiter
            finally:
                broadcaster.unsubscribe(flow_channel(run.execution_id), queue)
    except LockedError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_LOCKED

    run = await manager.get(project, run.execution_id)
    if args.json:
        print(run.model_dump_json(indent=2, fallback=str))
    else:
        print_report(run)
        if run.status is FlowRunStatus.AWAITING_INPUT:
            print("\nThe run waits for your input: open it in the UI (Flows › Run) to continue.")
    if run.status is FlowRunStatus.COMPLETED:
        return EXIT_OK
    if run.status is FlowRunStatus.AWAITING_INPUT:
        return EXIT_WAITING
    return EXIT_FAILED


async def cmd_flow_check(args) -> int:
    from visual_agent_forge.backend.services.flows.flow_check_service import check_flow
    from visual_agent_forge.backend.services.flows.flow_loader_service import (
        FlowLoaderError,
        FlowLoaderService,
    )
    from visual_agent_forge.schemas.flows import validate_form_values

    project = resolve_project(args.project)
    try:
        flow = FlowLoaderService().load_flow_by_id(args.flow, Path(project.path))
    except FlowLoaderError as exc:
        print(f"Cannot load flow '{args.flow}': {exc}", file=sys.stderr)
        return EXIT_NOT_STARTED
    inputs = parse_inputs(args.input, args.inputs_file) if (args.input or args.inputs_file) else None
    if inputs is not None and flow.inputs:
        try:
            inputs = validate_form_values(flow.inputs, inputs, use_defaults=True)
        except ValueError as exc:
            print(f"Flow inputs: {exc}", file=sys.stderr)
            return EXIT_NOT_STARTED
    problems = check_flow(flow, project, inputs)
    if not problems:
        print(f"✔ {args.flow}: no problems")
        return EXIT_OK
    print_problems(problems)
    return EXIT_NOT_STARTED if any(p.severity == "error" for p in problems) else EXIT_OK


async def cmd_flow_list(args) -> int:
    from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderService

    project = resolve_project(args.project)
    for info in FlowLoaderService().list_flow_infos(Path(project.path)):
        declared = ", ".join(
            f"{f.name}{'' if f.required else '?'}:{f.type.value}" for f in info.config.inputs
        )
        print(f"{info.id:<30} {info.name}" + (f"  [inputs: {declared}]" if declared else ""))
    return EXIT_OK


async def cmd_flow_runs(args) -> int:
    from visual_agent_forge.backend.services.flows.flow_run_manager import FlowRunManager

    project = resolve_project(args.project)
    runs = await FlowRunManager().list(project, args.flow, args.limit)
    for run in runs:
        if args.status and run.status.value != args.status:
            continue
        stamp = run.updated_at.strftime("%Y-%m-%d %H:%M")
        error = f"  {_short(run.error, 80)}" if run.error else ""
        print(f"{stamp}  {run.status.value:<15} {run.flow_id:<25} {run.session_id:<30} {run.execution_id}{error}")
    return EXIT_OK


async def cmd_flow_record(args) -> int:
    from visual_agent_forge.backend.services.flows.flow_run_manager import FlowRunManager, FlowRunNotFound

    project = resolve_project(args.project)
    try:
        markdown, path = await FlowRunManager().record(project, args.execution_id)
    except FlowRunNotFound:
        print(f"No run '{args.execution_id}' (see vaf flow runs).", file=sys.stderr)
        return EXIT_NOT_STARTED
    if args.print:
        print(markdown, end="")
    else:
        print(f"Run record: {path}")
    return EXIT_OK


async def cmd_triggers_list(args) -> int:
    from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderService
    from visual_agent_forge.backend.services.flows.trigger_service import TriggerService

    project = resolve_project(args.project)
    service = TriggerService()
    found = False
    for info in FlowLoaderService().list_flow_infos(Path(project.path)):
        if not info.config.triggers or (args.flow and info.id != args.flow):
            continue
        for trigger in await service.list(project, info.id):
            found = True
            state = "on " if trigger.enabled else "off"
            spec = f"{trigger.kind} {trigger.spec}"
            nxt = f"next {trigger.next_fire.astimezone():%Y-%m-%d %H:%M}" if trigger.next_fire else ""
            if trigger.kind in ("folder", "mail", "watch") and trigger.enabled:
                nxt = "watching"  # files, mails, results: not times
            if trigger.kind == "webhook" and trigger.enabled:
                nxt = trigger.url or ""
            if trigger.kind in ("after", "knowledge") and trigger.enabled:
                nxt = "waiting"
            last = trigger.recent[0] if trigger.recent else None
            last_text = f"  last: {last.outcome} {last.fired_at.astimezone():%Y-%m-%d %H:%M}" if last else ""
            if last and last.subject:
                last_text += f" ({last.subject})"
            problem = f"  ! {trigger.problem}" if trigger.problem else ""
            print(f"{state}  {info.id:<25} {trigger.id:<15} {spec:<22} {nxt:<22}{last_text}{problem}")
    if not found:
        print("No triggers (a flow gets them with 'triggers:' in its file).")
    return EXIT_OK


async def cmd_triggers_switch(args) -> int:
    from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderError
    from visual_agent_forge.backend.services.flows.trigger_service import (
        TriggerNotFound,
        TriggerService,
        TriggerSetupError,
    )

    project = resolve_project(args.project)
    try:
        trigger_id = await _trigger_id(project, args.flow, args.trigger)
        info = await TriggerService().set_enabled(project, args.flow, trigger_id, args.triggers_command == "on")
    except (TriggerNotFound, TriggerSetupError, FlowLoaderError) as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_NOT_STARTED
    nxt = f", next {info.next_fire.astimezone():%Y-%m-%d %H:%M}" if info.next_fire else ""
    if info.kind == "folder" and info.enabled:
        nxt = f", watching {info.spec}/ (files already there are left alone)"
    if info.kind == "knowledge" and info.enabled:
        nxt = ", waiting for new or changed documents (those indexed now are left alone)"
    if info.kind == "after" and info.enabled:
        nxt = f", waiting for runs of {info.spec} that end {' or '.join(info.statuses)}"
    if info.kind == "webhook" and info.enabled:
        nxt = f", URL {info.url} (secret: whoever has it can start the flow)"
    if info.kind == "watch" and info.enabled:
        nxt = f", calling {info.spec} every {info.poll}" + (f" (fires when {info.when})" if info.when else "")
    if info.kind == "mail" and info.enabled:
        nxt = f", checking mail folder '{info.spec}' every {info.poll} (mails already there are left alone)"
    print(f"Trigger '{info.id}' of flow '{args.flow}' is {'on' if info.enabled else 'off'}{nxt}. "
          "A running VAF picks this up within half a minute.")
    return EXIT_OK


async def cmd_triggers_fire(args) -> int:
    """A test fire in this process: the trigger's inputs and session; waits for the run."""
    from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderError
    from visual_agent_forge.backend.services.flows.flow_run_manager import flow_run_manager
    from visual_agent_forge.backend.services.flows.trigger_service import (
        TriggerNotFound,
        TriggerService,
        TriggerSetupError,
    )
    from visual_agent_forge.schemas.flow_runs import FlowRunStatus

    project = resolve_project(args.project)
    install_approval_decider(interactive=sys.stdin.isatty() and not args.json)
    try:
        trigger_id = await _trigger_id(project, args.flow, args.trigger)
        fire = await TriggerService().fire_now(project, args.flow, trigger_id)
    except (TriggerNotFound, TriggerSetupError, FlowLoaderError) as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_NOT_STARTED
    if fire.outcome != "started" or not fire.execution_id:
        print(f"Trigger '{trigger_id}': {fire.outcome}: {fire.reason}", file=sys.stderr)
        return EXIT_LOCKED if fire.outcome == "skipped" else EXIT_NOT_STARTED
    if not args.json:
        print(f"▶ {args.flow} · trigger {trigger_id} · run {fire.execution_id}")
    await flow_run_manager.wait(fire.execution_id)
    run = await flow_run_manager.get(project, fire.execution_id)
    if args.json:
        print(run.model_dump_json(indent=2, fallback=str))
    else:
        print_report(run)
    if run.status is FlowRunStatus.COMPLETED:
        return EXIT_OK
    return EXIT_WAITING if run.status is FlowRunStatus.AWAITING_INPUT else EXIT_FAILED


async def _trigger_id(project, flow_id: str, trigger_id: str | None) -> str:
    """The trigger named, or the flow's only one."""
    from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderService
    from visual_agent_forge.backend.services.flows.trigger_service import TriggerNotFound

    triggers = FlowLoaderService().load_flow_by_id(flow_id, Path(project.path)).triggers
    if trigger_id:
        return trigger_id
    if len(triggers) == 1:
        return triggers[0].id
    names = ", ".join(t.id for t in triggers) or "none"
    raise TriggerNotFound(f"Flow '{flow_id}' has several triggers or none ({names}): name one.")


async def cmd_knowledge_reindex(args) -> int:
    from visual_agent_forge.backend.forge.tools.library.knowledge_search import with_knowledge
    from visual_agent_forge.backend.services.knowledge.ingestor import KnowledgeIngestor
    from visual_agent_forge.backend.services.knowledge.knowledge_service import normalize_sub_path

    project = resolve_project(args.project)
    folder = normalize_sub_path(args.folder).rstrip("/") if args.folder else None
    def progress(done: int, total: int, current: str | None) -> None:
        if current:
            print(f"  [{done + 1}/{total}] {current}", file=sys.stderr, flush=True)

    result = await asyncio.to_thread(
        with_knowledge, project,
        lambda db: KnowledgeIngestor(db).ingest_directory(
            Path(project.knowledge_dir), folder, force=args.force, progress=progress
        ),
    )
    print(
        f"knowledge/{folder or ''}: {result.indexed} indexed, {result.skipped} unchanged, "
        f"{result.removed} removed, {len(result.errors)} failed"
    )
    for error in result.errors:
        print(f"  ✘ {error}")
    return EXIT_FAILED if result.errors else EXIT_OK


async def cmd_knowledge_add(args) -> int:
    """Loads a web page into knowledge/ and indexes its folder."""
    from visual_agent_forge.backend.services.knowledge import web_import

    project = resolve_project(args.project)
    try:
        page, result, _ = await asyncio.to_thread(web_import.add, project, args.url, args.folder, False)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_FAILED
    replaced = " (replaced the earlier copy)" if result.replaced else ""
    print(f"{page.title}: knowledge/{result.saved[0]}, {len(page.markdown)} characters{replaced}")
    args.force = False
    return await cmd_knowledge_reindex(args)


async def cmd_setup(args) -> int:
    """Checks Ollama and the configured models; pulls missing ones."""
    from visual_agent_forge import setup_check

    status = await asyncio.to_thread(setup_check.check)
    if args.models:
        if not sys.stdin.isatty():
            print("--models asks in a terminal.", file=sys.stderr)
            return EXIT_FAILED
        setup_check.save_app_settings(setup_check.choose_models(status))
        print(f"Saved in {setup_check.settings.VAF_DIR / '.env'}; restart Visual Agent Forge to use them.\n")
        status = await asyncio.to_thread(setup_check.check)
    print(f"Ollama: {status.ollama_url}" + (f" (v{status.server_version})" if status.server_version else ""))
    setup_check.describe(status)
    if not status.reachable:
        return EXIT_FAILED
    wanted = [m for m in status.missing if m.required or args.with_vision]
    decisions = status.decisions
    if args.with_decisions and not decisions.installed:
        wanted.append(setup_check.RequiredModel("decisions", decisions.model, False, "decision steps"))
    if not wanted:
        print("✔ All required models are installed.")
        return EXIT_OK
    if not args.yes:
        if not sys.stdin.isatty():
            print("Missing models; run 'vaf setup --yes' to pull them.", file=sys.stderr)
            return EXIT_FAILED
        names = ", ".join(m.name for m in wanted)
        if input(f"Pull {names}? [Y/n] ").strip().lower() not in ("", "y", "yes", "j", "ja"):
            return EXIT_FAILED
    results = [await asyncio.to_thread(setup_check.pull_in_terminal, m.name) for m in wanted]
    return EXIT_OK if all(results) else EXIT_FAILED


async def cmd_tools(args) -> int:
    from visual_agent_forge.backend.forge.tools import reference

    if args.markdown:
        sys.stdout.write(reference.render_markdown())
        return EXIT_OK
    try:
        sys.stdout.write(reference.render_text(args.tool))
    except KeyError:
        raise CliError(f"Unknown tool '{args.tool}'. 'vaf tools' lists them.") from None
    return EXIT_OK


async def cmd_tool_calls(args) -> int:
    """The tool call log (append-only): what agents ran, oldest first."""
    from visual_agent_forge.backend.core.database import get_session_by_path
    from visual_agent_forge.backend.services.tool_call_log import tool_calls

    project = resolve_project(args.project)
    with get_session_by_path(project.db_path) as db:
        rows = list(reversed(tool_calls(db, args.session, args.job, args.limit)))
        if args.json:
            print(json.dumps([{
                "started_at": r.started_at.isoformat(), "duration": round(r.duration, 3),
                "session_id": r.session_id, "job_id": r.job_id, "agent_id": r.agent_id,
                "flow_exec_id": r.flow_exec_id, "tool": r.tool, "args": json.loads(r.args_json),
                "approval": r.approval, "executed": r.executed, "is_error": r.is_error, "result": r.result,
            } for r in rows], indent=2, ensure_ascii=False))
            return EXIT_OK
        for r in rows:
            mark = "✘" if r.is_error else ("✔" if r.executed else "–")
            approval = f" [{r.approval}]" if r.approval else ""
            print(f"{r.started_at:%Y-%m-%d %H:%M:%S} {mark} {r.tool}{approval} {_short(r.args_json, 70)}"
                  f"  ({r.agent_id or '?'}, {r.session_id or '?'})")
            if r.is_error or args.results:
                print(f"    → {_short(r.result or '', 110)}")
    return EXIT_OK


async def cmd_examples_list(args) -> int:
    from visual_agent_forge.backend.core import examples

    have = examples.installed(resolve_project(args.project).path) if _registered_projects() else []
    for name, pack in examples.packs().items():
        if pack.get("hidden") and name not in have:  # still added by name
            continue
        mark = "*" if name in have else " "
        print(f"{mark} {name:<16} {pack.get('title', name):<16} {pack.get('description', '')}")
    return EXIT_OK


def _print_example_result(result) -> None:
    for rel in result.added:
        print(f"  + {rel}")
    for rel in result.updated:
        print(f"  ~ {rel}")
    for rel in result.kept:
        print(f"  ! {rel}  (changed in the project: kept; --force replaces it)")
    print(f"{len(result.added)} added, {len(result.updated)} updated, {len(result.kept)} kept, "
          f"{result.unchanged} unchanged.")


async def cmd_examples_add(args) -> int:
    from visual_agent_forge.backend.core import examples

    project = resolve_project(args.project)
    try:
        result = examples.install(project.path, args.packs, force=args.force)
    except ValueError as err:
        raise CliError(str(err)) from err
    _print_example_result(result)
    return EXIT_OK


async def cmd_examples_update(args) -> int:
    from visual_agent_forge.backend.core import examples

    project = resolve_project(args.project)
    names = args.packs or examples.installed(project.path)
    try:
        result = examples.install(project.path, names, with_core=not args.packs, force=args.force)
    except ValueError as err:
        raise CliError(str(err)) from err
    _print_example_result(result)
    return EXIT_OK


async def cmd_projects(args) -> int:
    active = _active_project_id()
    for info in _registered_projects():
        mark = "*" if info.id == active else " "
        print(f"{mark} {info.slug:<25} {info.name:<30} {info.path}")
    return EXIT_OK


# --- entry point -----------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vaf", description="Visual Agent Forge without the UI.")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="log info messages to stderr (put it before the command: vaf -v flow run ...)")
    sub = parser.add_subparsers(dest="command", required=True)

    def with_project(p: argparse.ArgumentParser) -> argparse.ArgumentParser:
        p.add_argument("--project", "-p", help="project slug or id (default: the UI's active project)")
        return p

    def with_inputs(p: argparse.ArgumentParser) -> None:
        p.add_argument("--input", "-i", action="append", metavar="KEY=VALUE", help="flow input (repeatable)")
        p.add_argument("--inputs-file", metavar="FILE", help="JSON object with flow inputs")

    sub.add_parser("projects", help="list projects (* = active in the UI)").set_defaults(func=cmd_projects)

    flow = sub.add_parser("flow", help="run and inspect flows").add_subparsers(dest="flow_command", required=True)
    with_project(flow.add_parser("list", help="list flows and their inputs")).set_defaults(func=cmd_flow_list)

    check = with_project(flow.add_parser("check", help="consistency check (no LLM calls)"))
    check.add_argument("flow", help="flow id: the file name in flows/ without .md")
    with_inputs(check)
    check.set_defaults(func=cmd_flow_check)

    run = with_project(flow.add_parser("run", help="run a flow and wait for the end"))
    run.add_argument("flow", help="flow id: the file name in flows/ without .md")
    run.add_argument("--session", "-s", help="session to run in (default: a new one)")
    with_inputs(run)
    run.add_argument("--skip-checks", action="store_true", help="start despite check errors")
    run.add_argument("--json", action="store_true", help="print the final run state as JSON")
    run.set_defaults(func=cmd_flow_run)

    runs = with_project(flow.add_parser("runs", help="recent runs"))
    runs.add_argument("flow", nargs="?", help="only runs of this flow")
    runs.add_argument("--status", choices=["running", "paused", "awaiting_input", "completed", "failed", "cancelled"],
                      help="only runs with this status")
    runs.add_argument("--limit", type=int, default=20, help="number of runs (default 20)")
    runs.set_defaults(func=cmd_flow_runs)

    record = with_project(flow.add_parser("record", help="the run record: what happened in a run, as Markdown"))
    record.add_argument("execution_id", help="the run id (vaf flow runs)")
    record.add_argument("--print", action="store_true", help="print the record instead of where it was saved")
    record.set_defaults(func=cmd_flow_record)

    triggers = sub.add_parser("triggers", help="the flows' triggers (schedules)").add_subparsers(
        dest="triggers_command", required=True)
    tlist = with_project(triggers.add_parser("list", help="triggers with their state and next fire"))
    tlist.add_argument("flow", nargs="?", help="only this flow")
    tlist.set_defaults(func=cmd_triggers_list)
    for name, text in (("on", "switch a trigger on"), ("off", "switch a trigger off")):
        switch = with_project(triggers.add_parser(name, help=text))
        switch.add_argument("flow", help="flow id: the file name in flows/ without .md")
        switch.add_argument("trigger", nargs="?", help="trigger id (default: the flow's only trigger)")
        switch.set_defaults(func=cmd_triggers_switch)
    tfire = with_project(triggers.add_parser("fire", help="fire a trigger now (a test run) and wait for the end"))
    tfire.add_argument("flow", help="flow id: the file name in flows/ without .md")
    tfire.add_argument("trigger", nargs="?", help="trigger id (default: the flow's only trigger)")
    tfire.add_argument("--json", action="store_true", help="print the final run state as JSON")
    tfire.set_defaults(func=cmd_triggers_fire)

    setup = sub.add_parser("setup", help="check Ollama and pull missing models")
    setup.add_argument("--yes", "-y", action="store_true", help="pull without asking (e.g. in scripts)")
    setup.add_argument("--models", action="store_true",
                       help="choose the chat, vision and embeddings models (asks; suggests the defaults)")
    setup.add_argument("--with-vision", action="store_true",
                       help="also pull the optional vision model (VAF_DEFAULT_VISION_MODEL)")
    setup.add_argument("--with-decisions", action="store_true",
                       help="also pull the model of decision steps (VAF_DECISION_MODEL, several GB)")
    setup.set_defaults(func=cmd_setup)

    tools = sub.add_parser("tools", help="list tools, or show one with its parameters")
    tools.add_argument("tool", nargs="?", help="tool name, e.g. smtp_send_email")
    tools.add_argument("--markdown", action="store_true",
                       help="the full reference as Markdown (docs/reference/tools.md)")
    tools.set_defaults(func=cmd_tools)

    calls = with_project(sub.add_parser("tool-calls", help="the log of tool calls agents made"))
    calls.add_argument("--session", "-s", help="only this session (and its sub-sessions)")
    calls.add_argument("--job", help="only this job")
    calls.add_argument("--limit", type=int, default=50, help="newest N calls (default 50)")
    calls.add_argument("--results", action="store_true", help="also show the results of successful calls")
    calls.add_argument("--json", action="store_true", help="as JSON")
    calls.set_defaults(func=cmd_tool_calls)

    ex = sub.add_parser("examples", help="example packs: list, add to a project, bring up to date").add_subparsers(
        dest="examples_command", required=True)
    with_project(ex.add_parser("list", help="the packs (* = in the project)")).set_defaults(func=cmd_examples_list)
    ex_add = with_project(ex.add_parser("add", help="add packs to the project"))
    ex_add.add_argument("packs", nargs="+", help="e.g. mail arbeitszeugnis")
    ex_add.add_argument("--force", action="store_true", help="also replace files changed in the project")
    ex_add.set_defaults(func=cmd_examples_add)
    ex_up = with_project(ex.add_parser(
        "update", help="bring packs up to date: files you did not change are replaced, changed ones kept"))
    ex_up.add_argument("packs", nargs="*", help="default: the core and every pack in the project")
    ex_up.add_argument("--force", action="store_true", help="also replace files changed in the project")
    ex_up.set_defaults(func=cmd_examples_update)

    knowledge = sub.add_parser("knowledge", help="knowledge base").add_subparsers(dest="knowledge_command", required=True)
    reindex = with_project(knowledge.add_parser("reindex", help="(re)index the knowledge folder"))
    reindex.add_argument("--folder", help="only this sub-folder, e.g. 'contracts'")
    reindex.add_argument("--force", action="store_true",
                         help="re-index unchanged files too (e.g. after changing the embeddings model)")
    reindex.set_defaults(func=cmd_knowledge_reindex)
    add = with_project(knowledge.add_parser(
        "add", help="load a web page (Wikipedia: with tables and infobox) into the knowledge folder and index it"))
    add.add_argument("url", help="e.g. https://de.wikipedia.org/wiki/Apollo_11")
    add.add_argument("--folder", default=WEB_FOLDER, help=f"sub-folder of knowledge/ (default '{WEB_FOLDER}')")
    add.set_defaults(func=cmd_knowledge_add)
    evaluate = with_project(knowledge.add_parser(
        "eval", help=f"measure the search with the questions of {settings.KNOWLEDGE_EVAL_FILE}"))
    evaluate.add_argument("--rerank", action="store_true", help="also measure reranking (a model call per question)")
    evaluate.add_argument("--rerank-decision", action="store_true",
                          help="also measure reranking with System One (VAF_DECISION_MODEL; a call per question)")
    evaluate.add_argument("--keyword-weights", type=_weights, default=(), metavar="W,W",
                          help="also measure the search with these keyword weights (meaning = 1), e.g. 0.75,0.5,0.25")
    evaluate.add_argument("--reranker", action="store_true",
                          help="also measure reranking by a dedicated reranking model (VAF_RERANKER_MODEL)")
    evaluate.add_argument("--rerank-candidates", type=int, default=None, metavar="N",
                          help=f"how many hits the rerankings read (default VAF_RERANK_CANDIDATES, "
                          f"{settings.RERANK_CANDIDATES})")
    evaluate.add_argument("--rrf-k", type=_ks, default=(), metavar="K,K",
                          help="also measure the search with these k of the rank fusion, e.g. 10,20,30 "
                          "(with --keyword-weights: every combination)")
    evaluate.add_argument("--json", action="store_true", help="the results as JSON")
    evaluate.add_argument("--no-save", action="store_true", help="do not keep this run for comparison")
    evaluate.add_argument("--init", action="store_true", help=f"create {settings.KNOWLEDGE_EVAL_FILE} with an example")
    evaluate.add_argument("--file", help=f"another questions file instead of the project's {settings.KNOWLEDGE_EVAL_FILE}, "
                          "e.g. tests/data/hybride_suche/knowledge_eval.yaml")
    evaluate.set_defaults(func=cmd_knowledge_eval)

    bench = sub.add_parser("bench", help="measure models as agents on this computer (two prompts with tool calls)")
    bench.add_argument("models", nargs="*", metavar="model",
                       help=f"Ollama models to measure one after the other (default VAF_DEFAULT_MODEL, "
                       f"{settings.DEFAULT_MODEL})")
    bench.add_argument("--agent", type=_names, metavar="AGENT,AGENT",
                       help="the project template's agents to run each model as, e.g. "
                       "vaf_slim,vaf_default,vaf_max (default vaf_default)")
    bench.add_argument("--thinking-history", action=argparse.BooleanOptionalAction, default=None,
                       help="include_thinking_history for the agents: --thinking-history (keep the thinking of "
                       "earlier turns) or --no-thinking-history (default: the agent's, auto: left out for gemma4, "
                       "kept for other models)")
    bench.add_argument("--warm", action="store_true",
                       help="do not unload a model first (its first prompt then is no cold start)")
    bench.add_argument("--num-ctx", type=int, metavar="N",
                       help="context size for all agents (default: each agent's own)")
    bench.add_argument("--option", action="append", type=_option, metavar="KEY=VALUE",
                       help="an Ollama option for all models, e.g. think=false or draft_num_predict=4 (repeatable)")
    bench.add_argument("--note", help="written into the report, e.g. 'Ryzen AI Max 385, 64 GB, Vulkan'")
    bench.add_argument("--json", action="store_true", help="the results as JSON")
    bench.add_argument("--no-save", action="store_true",
                       help=f"do not keep the report in {settings.DIR / settings.BENCH_DIRNAME}")
    bench.set_defaults(func=cmd_bench)

    build = sub.add_parser("bench-build", help="measure models as flow builders: the same requests with Build a "
                           "flow, each model as vaf_flow_writer (unattended, takes hours)")
    build.add_argument("models", nargs="+", metavar="model", help="Ollama models to build with, one after the other")
    build.add_argument("--task", metavar="TASK,TASK",
                       help="the requests to build (default all): sources (Collect sources: search, read, rate, "
                       "review), reminders (payment reminders from a CSV), minutes (tasks from meeting minutes: parts, merge, a "
                       "review that edits, a draft per person)")
    build.add_argument("--reviewer", metavar="MODEL",
                       help="also a design review in each build, by this model as vaf_flow_reviewer")
    build.add_argument("--num-ctx", type=int, metavar="N", help="context size for the builder (default its own)")
    build.add_argument("--option", action="append", type=_option, metavar="KEY=VALUE",
                       help="an Ollama option for the builder, e.g. think=false (repeatable)")
    build.add_argument("--reviewer-option", action="append", type=_option, metavar="KEY=VALUE",
                       help="an Ollama option for the reviewer (repeatable; default: its own, think: false)")
    build.add_argument("--note", help="written into the report, e.g. 'Ryzen AI Max 385, 64 GB, Vulkan'")
    build.add_argument("--json", action="store_true", help="the results as JSON")
    build.set_defaults(func=cmd_bench_build)
    return parser


def _current_chunking() -> str:
    from visual_agent_forge.backend.services.knowledge.ingestor import current_chunking

    return current_chunking()


def _weights(value: str) -> tuple[float, ...]:
    try:
        weights = tuple(float(part) for part in value.replace(";", ",").split(",") if part.strip())
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{value}' is not a list of numbers like 0.75,0.5") from None
    if any(w < 0 for w in weights):
        raise argparse.ArgumentTypeError("keyword weights are 0 or more")
    return weights


def _ks(value: str) -> tuple[int, ...]:
    try:
        ks = tuple(int(part) for part in value.replace(";", ",").split(",") if part.strip())
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{value}' is not a list of whole numbers like 10,20") from None
    if any(k < 1 for k in ks):
        raise argparse.ArgumentTypeError("k is 1 or more")
    return ks


def _place(value: int | None) -> str:
    return "–" if value is None else str(value)


def print_eval(evaluation: Any, before: dict[str, Any] | None) -> None:
    from visual_agent_forge.backend.services.knowledge import knowledge_eval

    setup = evaluation.setup
    print(f"{Path(evaluation.questions_file or settings.KNOWLEDGE_EVAL_FILE).name}: {len(evaluation.results)} questions · {setup['embeddings_model']} · "
          f"{setup['files']} files, {setup['chunks']} chunks (Ø {setup['avg_chunk_chars']} characters) · "
          f"chunk setting {setup['chunk_tokens_setting']}"
          + (f" · rerank {setup['rerank_model']}" if setup.get("rerank_model") else "")
          + (f" · rerank_decision {setup['rerank_decision_model']}" if setup.get("rerank_decision_model") else "")
          + (f" · reranker {setup['reranker_model']}" if setup.get("reranker_model") else "")
          + (f" · {setup['rerank_candidates']} candidates" if setup.get("rerank_candidates") else ""))
    current = _current_chunking()
    if setup["chunk_tokens_setting"] != current:
        print(f"  ⚠ The index was not made with the current chunk setting ({current}): "
              "`vaf knowledge reindex` first to measure it.")
    keys = list(evaluation.summaries)
    widths = {key: max(9, len(key) + 2) for key in keys}
    print("\n  " + "".join(f"{key:>{widths[key]}}" for key in keys) + "  question")
    for result in evaluation.results:
        if result.error:
            print("  " + "".join(f"{'!':>{widths[key]}}" for key in keys) + f"  {result.question}\n      error: {result.error}")
            continue
        print("  " + "".join(f"{_place(knowledge_eval.place_of(result, key)):>{widths[key]}}" for key in keys)
              + f"  {result.question}")
        for piece, near in (result.missing or {}).items():
            print(f"      ✘ \"{piece}\" is in no chunk" + (f" of {result.file}" if result.file else "")
                  + (f"; closest, in {near['file']}: \"{near['text']}\"" if near else "; no chunk has its words"))
    label = max(10, *(len(key) + 1 for key in keys))
    print(f"\n  {'':{label}}{'top 1':>8}{'top ' + str(knowledge_eval.TOP):>8}{'MRR':>7}{'not found':>11}"
          f"{'s/question':>12}")
    for key, summary in evaluation.summaries.items():
        n = summary.questions
        seconds = f"{summary.seconds:.1f}" if summary.seconds is not None else ""
        print(f"  {key:{label}}{f'{summary.top1}/{n}':>8}{f'{summary.top5}/{n}':>8}{summary.mrr:>7.2f}{summary.missing:>11}"
              f"{seconds:>12}")
    print("  (places: search = hybrid search as in the Knowledge view; meaning / keywords = each side alone; "
          "– = not among the first " f"{knowledge_eval.SEARCH_DEPTH} / {knowledge_eval.SIDE_DEPTH})")
    if any(key.startswith(("kw ", "k ")) for key in keys):
        print(f"  (the hybrid search fused otherwise: kw 0.5 = the keyword side counts 0.5, the meaning side 1; "
              f"k 10 = a place counts 1/(10 + place); search uses kw {settings.KNOWLEDGE_KEYWORD_WEIGHT:g}, "
              f"k {settings.KNOWLEDGE_RRF_K} (VAF_KNOWLEDGE_KEYWORD_WEIGHT, VAF_KNOWLEDGE_RRF_K))")
    skipped = sum(not r.in_index and not r.error for r in evaluation.results)
    if skipped:
        print(f"  {skipped} question(s) not counted: expected text in no chunk (copy the document's wording, "
              "or split the answer into a list of pieces)")
    if before:
        old = (before.get("summaries") or {}).get("search")
        new = evaluation.summaries["search"]
        if old:
            print(f"\nCompared with the run of {before.get('started_at')}: search top {knowledge_eval.TOP} "
                  f"{old['top5']} → {new.top5}, top 1 {old['top1']} → {new.top1}, MRR {old['mrr']:.2f} → {new.mrr:.2f}")
            old_setup = before.get("setup") or {}
            diff = {k: (old_setup.get(k), v) for k, v in evaluation.setup.items() if old_setup.get(k) != v}
            if diff:
                print("  setup changed: " + ", ".join(f"{k} {a} → {b}" for k, (a, b) in diff.items()))
        for question, then, now in knowledge_eval.changes(evaluation, before):
            print(f"  {_place(then):>3} → {_place(now):<3} {question}")


async def cmd_knowledge_eval(args) -> int:
    from visual_agent_forge.backend.forge.tools.library.knowledge_search import with_knowledge
    from visual_agent_forge.backend.services.knowledge import knowledge_eval

    project = resolve_project(args.project)
    if args.init:
        try:
            path = knowledge_eval.write_example(project)
        except knowledge_eval.EvalFileError as err:
            print(f"✘ {err}", file=sys.stderr)
            return EXIT_FAILED
        print(f"Created {path}: replace the example with your questions, then run `vaf knowledge eval`.")
        return EXIT_OK

    def progress(done: int, total: int, question: str) -> None:
        print(f"  [{done + 1}/{total}] {question}", file=sys.stderr, flush=True)

    try:
        evaluation = await asyncio.to_thread(
            with_knowledge, project, lambda db: knowledge_eval.run(project, db, rerank=args.rerank, progress=progress,
                                                          rerank_decision=args.rerank_decision,
                                                          reranker_model=args.reranker,
                                                          rerank_candidates=args.rerank_candidates,
                                                          questions_file=Path(args.file) if args.file else None,
                                                          keyword_weights=args.keyword_weights,
                                                          rrf_ks=args.rrf_k))
    except knowledge_eval.EvalFileError as err:
        print(f"✘ {err}", file=sys.stderr)
        return EXIT_FAILED
    before = knowledge_eval.previous(project, evaluation.questions_file)
    if not args.no_save:
        knowledge_eval.save(project, evaluation)
    if args.json:
        print(json.dumps(evaluation.to_json(), ensure_ascii=False, indent=2))
    else:
        print_eval(evaluation, before)
        if evaluation.path:
            print(f"\nSaved: {evaluation.path}")
    return EXIT_FAILED if any(r.error for r in evaluation.results) else EXIT_OK


def _names(value: str) -> list[str]:
    names = [name.strip() for name in value.split(",") if name.strip()]
    if not names:
        raise argparse.ArgumentTypeError("no name given")
    return names


def _option(value: str) -> tuple[str, Any]:
    """KEY=VALUE of an Ollama option; the value as YAML reads it (4 -> 4, false -> False)."""
    import yaml

    key, sep, raw = value.partition("=")
    if not sep or not key.strip():
        raise argparse.ArgumentTypeError(f"'{value}' is not KEY=VALUE")
    try:
        return key.strip(), yaml.safe_load(raw)
    except yaml.YAMLError:
        return key.strip(), raw


async def cmd_bench(args) -> int:
    """The same agent turns with each model: speed and tool calls on this computer."""
    import tempfile

    from visual_agent_forge.backend.core.database import close_all_engines
    from visual_agent_forge.backend.services import model_bench

    models = args.models or [settings.DEFAULT_MODEL]
    options = dict(args.option or [])
    if args.num_ctx:
        options["num_ctx"] = args.num_ctx
    install_approval_decider(False)  # nobody approves: the bench's tools need none

    def progress(text: str) -> None:
        print(f"  {text}", file=sys.stderr, flush=True)

    with tempfile.TemporaryDirectory(prefix="vaf-bench-", ignore_cleanup_errors=True) as folder:
        try:
            bench = await model_bench.run(models, Path(folder), options, cold=not args.warm,
                                          note=args.note or "", progress=progress, agents=args.agent,
                                          thinking_history=args.thinking_history)
        except ValueError as err:
            raise CliError(str(err)) from None
        finally:
            close_all_engines()  # the database file is deleted with the folder (Windows: not while open)
    if not args.no_save:
        model_bench.save(bench)
    if args.json:
        print(json.dumps(bench.to_json(), ensure_ascii=False, indent=2))
    else:
        print(model_bench.markdown(bench))
        if bench.path:
            print(f"Saved: {bench.path}")
    return EXIT_FAILED if any(r.error for r in bench.results) else EXIT_OK


async def cmd_bench_build(args) -> int:
    """The same flow requests built with Build a flow by each model."""
    import tempfile

    from visual_agent_forge.backend.core.database import close_all_engines
    from visual_agent_forge.backend.services import build_bench

    try:
        tasks = build_bench.task_ids(args.task)
    except ValueError as err:
        raise CliError(str(err)) from None
    options = dict(args.option or [])
    if args.num_ctx:
        options["num_ctx"] = args.num_ctx
    install_approval_decider(False)  # a build runs no tool that asks
    out = build_bench.output_folder()

    def progress(text: str) -> None:
        stamp = datetime.now().strftime("%H:%M")
        print(f"  {stamp} {text}", file=sys.stderr, flush=True)

    with tempfile.TemporaryDirectory(prefix="vaf-bench-build-", ignore_cleanup_errors=True) as folder:
        try:
            bench = await build_bench.run(args.models, Path(folder), out, tasks, reviewer=args.reviewer,
                                          options=options, reviewer_options=dict(args.reviewer_option or []),
                                          note=args.note or "", progress=progress)
        finally:
            close_all_engines()  # the database file is deleted with the folder (Windows: not while open)
    build_bench.save(bench, out)
    if args.json:
        print(json.dumps(bench.to_json(), ensure_ascii=False, indent=2, default=str))
    else:
        print(build_bench.markdown(bench))
        print(f"Saved: {bench.path} (the flows and run records next to it)")
    return EXIT_FAILED if any(r.status != "completed" for r in bench.results) else EXIT_OK


def _quiet_logging(verbose: bool) -> None:
    """Logs go to stderr (stdout is for results, e.g. --json); only
    warnings unless --verbose."""
    import logging

    from visual_agent_forge.backend.core.logger import logger

    for handler in logger.handlers:
        if isinstance(handler, logging.StreamHandler) and not isinstance(handler, logging.FileHandler):
            handler.setStream(sys.__stderr__)
    logger.setLevel(logging.INFO if verbose else logging.WARNING)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    _quiet_logging(args.verbose)
    try:
        return asyncio.run(args.func(args))
    except CliError as exc:
        print(f"vaf: {exc}", file=sys.stderr)
        return EXIT_NOT_STARTED
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main())
