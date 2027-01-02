"""
Visual Agent Forge - Command Line: benches
==========================================
`vaf bench`, `vaf bench-build` and `vaf bench-flow`: models measured on
this computer as agents, as flow builders and in a flow. A command group
of `vaf` (cli.py builds the parser).

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from visual_agent_forge.cli import EXIT_FAILED, EXIT_OK, CliError, install_approval_decider
from visual_agent_forge.config import settings


def add_parsers(sub: Any) -> None:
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
    bench.add_argument("--together", action="store_true",
                       help="then run the models again all at once, each in its own session: how much one slows "
                       "the other (e.g. the NPU beside the GPU, which share the memory)")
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

    flow = sub.add_parser("bench-flow", help="measure models in a flow: the bench's meeting flow on its transcripts, "
                          "every agent step on the model, the task list counted against a key")
    flow.add_argument("models", nargs="+", metavar="model", help="Ollama models to run the flow with, in turn")
    flow.add_argument("--transcript", metavar="NAME,NAME",
                      help="the transcripts (default all): besprechung (775 words), besprechung_lang (3,900), "
                      "strategie_meeting (1,100), crm_meeting (700)")
    flow.add_argument("--runs", type=int, default=1, metavar="N", help="each transcript N times per model (default 1)")
    flow.add_argument("--num-ctx", type=int, metavar="N", help="context size for the flow's agents (default their own)")
    flow.add_argument("--option", action="append", type=_option, metavar="KEY=VALUE",
                      help="an Ollama option for every agent step, e.g. think=low or draft_num_predict=2 (repeatable)")
    flow.add_argument("--note", help="written into the report, e.g. 'Ryzen AI Max 385, 64 GB, Vulkan'")
    flow.add_argument("--json", action="store_true", help="the results as JSON")
    flow.set_defaults(func=cmd_bench_flow)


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
                                          thinking_history=args.thinking_history, together=args.together)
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
    return EXIT_FAILED if any(r.error for r in [*bench.results, *bench.together]) else EXIT_OK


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


async def cmd_bench_flow(args) -> int:
    """The bench's meeting flow with each model, the task lists counted."""
    import tempfile

    from visual_agent_forge.backend.core.database import close_all_engines
    from visual_agent_forge.backend.services import flow_bench, meeting_score

    try:
        transcripts = meeting_score.names(args.transcript)
    except ValueError as err:
        raise CliError(str(err)) from None
    if args.runs < 1:
        raise CliError("--runs is 1 or more")
    options = dict(args.option or [])
    if args.num_ctx:
        options["num_ctx"] = args.num_ctx
    install_approval_decider(False)  # the flow runs no tool that asks
    out = flow_bench.output_folder()

    def progress(text: str) -> None:
        stamp = datetime.now().strftime("%H:%M")
        print(f"  {stamp} {text}", file=sys.stderr, flush=True)

    with tempfile.TemporaryDirectory(prefix="vaf-bench-flow-", ignore_cleanup_errors=True) as folder:
        try:
            bench = await flow_bench.run(args.models, Path(folder), out, transcripts, runs=args.runs,
                                         options=options, note=args.note or "", progress=progress)
        finally:
            close_all_engines()  # the database file is deleted with the folder (Windows: not while open)
    flow_bench.save(bench, out)
    if args.json:
        print(json.dumps(bench.to_json(), ensure_ascii=False, indent=2, default=str))
    else:
        print(flow_bench.markdown(bench))
        print(f"Saved: {bench.path} (the run records next to it)")
    return EXIT_FAILED if any(r.status != "completed" for r in bench.results) else EXIT_OK
