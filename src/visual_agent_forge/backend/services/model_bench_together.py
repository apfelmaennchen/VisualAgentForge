"""
Visual Agent Forge - Models at the same time (`vaf bench --together`)
=====================================================================
After each model's run alone, the same models run again all at once, each
in its own session with the same two prompts: how much one slows the other
down. On a computer whose GPU and NPU share one memory (a Ryzen AI Max),
the NPU takes no compute from the GPU but memory bandwidth; only a run
side by side shows how much.

- Unloaded together first (with a cold start), so no model writes while
  another one still loads; started together.
- The report compares each model alone and together: writing (tokens per
  second over both prompts), reading (the first call, which reads the
  whole prompt) and the total, and says how long each ran beside the
  others. A model that finishes early leaves the other alone for the rest:
  its slowdown looks smaller than it is.
- Two models of the router's local Gufo cannot run together (it serves one
  at a time, a switch stops the other mid-run); one of them beside
  FastFlowLM or Ollama can.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from typing import Any

import httpx

from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services import model_bench, router_status
from visual_agent_forge.backend.services.job_slots import job_slots
from visual_agent_forge.backend.services.model_bench import Bench, ModelResult
from visual_agent_forge.schemas.models import is_cloud_model


async def check(models: list[str], agents: list[str]) -> None:
    """ValueError for models that cannot run together, said before the bench starts."""
    if len(models) < 2:
        raise ValueError("--together needs at least two models, e.g. vaf bench gemma4-26b-flm gemma4:26b --together")
    if len(set(models)) < len(models):
        raise ValueError("--together runs different models at once; a model twice is not measured this way")
    if len(agents) > 1:
        raise ValueError("--together runs one agent; give one --agent (or none: vaf_default)")
    if job_slots.limit < len(models):
        raise ValueError(f"--together needs {len(models)} agent turns at once; VAF_MAX_PARALLEL_JOBS is "
                         f"{job_slots.limit}")
    status = await router_status.fetch()
    local = [m for m in models if status and status.gufo and m in status.gufo.models]
    if len(local) > 1:
        raise ValueError(f"{', '.join(local)}: models of the router's local Gufo, which serves one at a time; "
                         "run one of them together with a FastFlowLM or Ollama model")


async def run_together(project: ProjectContext, agent: str, models: list[str], options: dict[str, Any],
                       cold: bool, client: httpx.Client, progress: Callable[[str], None] | None,
                       thinking_history: bool | None, first_index: int) -> list[ModelResult]:
    local = [m for m in models if not is_cloud_model(m)]
    if cold:
        for model in local:
            model_bench.unload(client, model)
    started = time.perf_counter()

    def note(text: str) -> None:
        if progress:
            progress(f"together: {text}")

    async def one(number: int, model: str) -> ModelResult:
        begin = time.perf_counter() - started
        result = await model_bench.bench_model(
            project, agent, model, first_index + number, options, False, client, note, thinking_history,
            agent_id=f"{model_bench.AGENT_ID}_{number + 1}")
        result.span = (begin, time.perf_counter() - started)
        return result

    results = await asyncio.gather(*(one(number, model) for number, model in enumerate(models)))
    if cold:
        for model in local:
            model_bench.unload(client, model)
    return list(results)


# --- the numbers -------------------------------------------------------------------


def writing_rate(result: ModelResult) -> float | None:
    """Tokens per second of writing over both prompts."""
    tokens = sum(p.generated_tokens for p in result.prompts)
    seconds = sum(p.generation for p in result.prompts)
    return tokens / seconds if seconds > 0 else None


def reading_rate(result: ModelResult) -> float | None:
    """The first call's pace: after a cold start it reads the whole prompt."""
    first = next((p.rounds[0] for p in result.prompts if p.rounds), None)
    return first[0] / first[1] if first and first[1] > 0 else None


def total(result: ModelResult) -> float:
    return sum(p.total for p in result.prompts)


def beside_others(result: ModelResult, others: list[ModelResult]) -> float | None:
    """The share of the model's run while at least one other one ran."""
    if result.span is None:
        return None
    start, end = result.span
    if end <= start:
        return None
    spans = sorted(o.span for o in others if o.span)
    covered, reach = 0.0, start
    for other_start, other_end in spans:
        low, high = max(other_start, reach), min(other_end, end)
        if high > low:
            covered += high - low
            reach = high
    return covered / (end - start)


def _rate(value: float | None, digits: int) -> str:
    return f"{value:,.{digits}f}" if value is not None else "–"


def _change(alone: float | None, together: float | None) -> str:
    if not alone or together is None:
        return "–"
    return f"{(together - alone) / alone:+.0%}"


def section(bench: Bench) -> list[str]:
    """The together run's table, then alone against together per model."""
    lines = ["", "## Together", "",
             "The same models at once, each in its own session with the same prompts"
             + (", unloaded together first." if bench.cold else "."), "",
             "| Model | Agent | Prompt | Load | Prefill | Generation | Tools | Total | Context | Cities | Warmest |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for result in bench.together:
        for prompt in result.prompts:
            cells = model_bench._cell(prompt, result.model)
            lines.append(f"| {result.model} | {result.agent} | {prompt.prompt} | " + " | ".join(cells) + " |")
    lines += ["", "Alone against together (writing: tokens per second over both prompts; reading: the first call, "
              "which reads the whole prompt; beside the others: the share of its run while another one ran, the "
              "rest it ran alone):", "",
              "| Model | Writing alone | together | change | Reading alone | together | change | Total alone "
              "| together | Beside the others |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    alone = {result.model: result for result in bench.results}
    for result in bench.together:
        before = alone.get(result.model)
        if before is None:
            continue
        w0, w1 = writing_rate(before), writing_rate(result)
        r0, r1 = reading_rate(before), reading_rate(result)
        share = beside_others(result, [o for o in bench.together if o is not result])
        side = f"{share:.0%} of {result.span[1] - result.span[0]:.0f} s" if share is not None and result.span else "–"
        lines.append(f"| {result.model} | {_rate(w0, 1)} | {_rate(w1, 1)} | {_change(w0, w1)} | {_rate(r0, 0)} | "
                     f"{_rate(r1, 0)} | {_change(r0, r1)} | {total(before):.1f} s | {total(result):.1f} s | {side} |")
    return lines + calls_section(bench)


def calls_section(bench: Bench) -> list[str]:
    """Each model call of the run together, as above for the runs alone:
    which call was slow beside the others (the first reading is one call,
    which may have met the other model's loading)."""
    lines = []
    for result in bench.together:
        for prompt in result.prompts:
            if prompt.rounds:
                calls = "; ".join(model_bench.call_text(prompt.rounds, i, prompt.prompt == 1 and bench.cold)
                                  for i in range(len(prompt.rounds)))
                lines.append(f"- {result.model} ({result.agent}), prompt {prompt.prompt}: {calls}")
    return ["", "Model calls per prompt, together:", "", *lines] if lines else []
