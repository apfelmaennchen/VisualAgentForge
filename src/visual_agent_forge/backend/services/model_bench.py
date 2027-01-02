"""
Visual Agent Forge - Model Benchmark (`vaf bench`)
==================================================
How fast and how reliably a model works as a VAF agent on this computer:
the same two prompts for every model, as an agent turn in a chat runs
(job worker, ReAct loop, tools, history, telemetry), so the numbers are
the ones the chat's telemetry shows.

- The project: a copy of the project template in a temporary folder
  (nothing of the user's projects is touched); its vaf_default, with the
  model under test and the weather stand-in (bench_weather_forecast:
  made-up hourly forecasts, no network) added to its tools.
- Per model: unloaded first (a cold start, as after a reboot or a model
  switch), then two prompts in one new session: four cities' forecasts,
  the second prompt also asks which city is warmest tomorrow (the answer
  is known from the stand-in's numbers).
- Measured per prompt like the telemetry under a chat answer: load,
  prefill, generation, tools, overhead, total, context. What Ollama tells
  about the model (`ollama show`) and about its memory while loaded
  (`ollama ps`) comes with it. Ollama reports the memory of the model it
  loaded; models with a draft head (MTP) may load more than it says.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import datetime
import json
import platform
import re
import shutil
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import httpx
import yaml
from sqlalchemy import select

from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.core.frontmatter import read_frontmatter
from visual_agent_forge.backend.core.project_loader import build_project_context
from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import resolve_job
from visual_agent_forge.backend.forge.tools.library import bench_weather_tool
from visual_agent_forge.backend.models.chat import SessionTurn
from visual_agent_forge.backend.forge.ollama_agent import thinking_history as thinking_history_rule
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services import job_service
from visual_agent_forge.backend.services.tool_call_log import tool_calls
from visual_agent_forge.config import settings
from visual_agent_forge.schemas.models import CLOUD_SETTING, is_cloud_model

AGENT_ID = "bench_agent"
AGENTS = ("vaf_slim", "vaf_default", "vaf_max")  # the template's three, smallest first
DEFAULT_AGENT = "vaf_default"
# The template's real weather skill would call Open-Meteo over the network
WEATHER_SKILL = "open_meteo_weather"
OLLAMA_TIMEOUT = 30.0
# The default agent sends weather questions to the web search; here the
# stand-in is the only source (no network: the model is measured)
AGENT_NOTE = ("\n\n### Benchmark\nWeather forecasts come from `bench_weather_forecast` "
              "(one call per city); there is no other weather source.\n")


@dataclass(frozen=True)
class Prompt:
    text: str
    # Per city the names a model may call it by
    places: tuple[tuple[str, ...], ...]
    asks_warmest: bool = False


CITIES = {
    "Hamburg": ("hamburg",),
    "Munich": ("munich", "münchen", "muenchen"),
    "Berlin": ("berlin",),
    "Cologne": ("cologne", "köln", "koeln"),
}
PROMPTS = (
    Prompt("What will the weather be like in Hamburg and Munich over the next three days?",
           (CITIES["Hamburg"], CITIES["Munich"])),
    Prompt("And in Berlin and Cologne? Which of the four cities will be warmest tomorrow? "
           "Name that city in the last line of your answer.",
           (CITIES["Berlin"], CITIES["Cologne"]), asks_warmest=True),
)


@dataclass
class ModelInfo:
    """What Ollama says about the model (show) and its memory while loaded (ps)."""
    family: str = ""
    parameters: str = ""
    quantization: str = ""
    max_context: int | None = None
    capabilities: list[str] = field(default_factory=list)
    loaded_bytes: int | None = None
    gpu_bytes: int | None = None
    loaded_context: int | None = None

    @property
    def gpu_share(self) -> float | None:
        if not self.loaded_bytes:
            return None
        return (self.gpu_bytes or 0) / self.loaded_bytes


@dataclass
class PromptResult:
    prompt: int
    load: float = 0.0
    prefill: float = 0.0
    prefill_tokens: int = 0
    generation: float = 0.0
    generated_tokens: int = 0
    tools: float = 0.0
    model_wall: float = 0.0
    overhead: float = 0.0
    total: float = 0.0
    context: int = 0
    context_limit: int = 0
    cloud: bool = False  # no load/prefill/generation timings (a cloud model)
    places_called: int = 0
    places_expected: int = 0
    other_tools: list[str] = field(default_factory=list)
    tool_errors: int = 0
    warmest: list[str] = field(default_factory=list)  # the right answer (ties: several)
    warmest_named: bool | None = None
    # Per model call of the turn: (prompt tokens Ollama reported, prefill
    # seconds, generated tokens). Ollama may report a call's whole prompt
    # even when most of it came from its cache: the seconds tell
    rounds: list[tuple[int, float, int]] = field(default_factory=list)
    answer: str = ""
    error: str | None = None

    @property
    def prefill_rate(self) -> float:
        return self.prefill_tokens / self.prefill if self.prefill > 0 else 0.0

    @property
    def generation_rate(self) -> float:
        return self.generated_tokens / self.generation if self.generation > 0 else 0.0


@dataclass
class ModelResult:
    model: str
    agent: str = DEFAULT_AGENT
    options: dict[str, Any] = field(default_factory=dict)  # the agent's, with the ones given
    thinking_history: str = ""  # the agent's include_thinking_history as resolved: "kept (auto: qwen35 family)"
    info: ModelInfo = field(default_factory=ModelInfo)
    prompts: list[PromptResult] = field(default_factory=list)
    error: str | None = None
    # The least the first call's prompt holds if the model gets the agent's
    # system prompt and tool descriptions (a text-length estimate, halved)
    expected_prompt: int = 0
    # Seconds from the start of a --together run to this model's start and end
    span: tuple[float, float] | None = None


@dataclass
class Bench:
    started: str
    ollama_version: str
    system: str
    note: str
    results: list[ModelResult] = field(default_factory=list)
    path: Path | None = None
    cold: bool = True  # models unloaded before their first prompt (not with --warm)
    together: list[ModelResult] = field(default_factory=list)  # --together: the same models at once

    def to_json(self) -> dict[str, Any]:
        data = asdict(self)
        data["path"] = str(self.path) if self.path else None
        return data


# --- the project and its agent ---------------------------------------------------


def make_project(folder: Path) -> ProjectContext:
    """A copy of the project template in `folder`; cloud models allowed (a
    model named for the bench is the user's choice)."""
    target = folder / "bench"
    shutil.copytree(settings.TEMPLATES_DIR, target)
    shutil.rmtree(target / settings.SKILLS_DIRNAME / WEATHER_SKILL, ignore_errors=True)
    (target / ".env").write_text(f"{CLOUD_SETTING}=true\n", encoding="utf-8")
    project = build_project_context("bench", "Bench", "bench", str(target))
    project.ensure_directories()
    return project


def template_agent(agent: str) -> Path:
    """The template's agent file; ValueError names the ones there are."""
    path = settings.TEMPLATES_DIR / settings.AGENTS_DIRNAME / f"{agent}.md"
    if not path.is_file():
        names = sorted(p.stem for p in path.parent.glob("*.md"))
        raise ValueError(f"The project template has no agent '{agent}'. Agents: {', '.join(names)}")
    return path


def write_agent(project: ProjectContext, agent: str, model: str, options: dict[str, Any],
                thinking_history: bool | None = None, agent_id: str = AGENT_ID) -> Path:
    """The template's agent with the model, the options given and the
    weather stand-in instead of the weather skill; `thinking_history` sets
    include_thinking_history (None: the template's, auto by the model)."""
    frontmatter, body = read_frontmatter(template_agent(agent))
    if thinking_history is not None:
        frontmatter["include_thinking_history"] = thinking_history
    frontmatter["name"] = agent_id
    frontmatter["model"] = model
    frontmatter["tools"] = [*(frontmatter.get("tools") or []), bench_weather_tool.NAME]
    frontmatter["skills"] = [s for s in frontmatter.get("skills") or [] if s != WEATHER_SKILL]
    frontmatter["options"] = {**(frontmatter.get("options") or {}), **options}
    path = Path(project.agents_dir) / f"{agent_id}.md"
    text = yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True)
    path.write_text(f"---\n{text}---\n{body.rstrip()}{AGENT_NOTE}", encoding="utf-8")
    return path


def agent_options(project: ProjectContext, agent_id: str = AGENT_ID) -> dict[str, Any]:
    """As the agent runs with them (num_ctx: default as its number)."""
    from visual_agent_forge.backend.core import agent_loader

    agent = agent_loader.load_from_file(Path(project.agents_dir) / f"{agent_id}.md")
    return agent.options.model_dump(exclude_none=True)


# --- Ollama ------------------------------------------------------------------------


def ollama_client() -> httpx.Client:
    return httpx.Client(timeout=OLLAMA_TIMEOUT)


def ollama_version(client: httpx.Client) -> str:
    try:
        return str(client.get(f"{settings.OLLAMA_URL}/api/version").json().get("version", "?"))
    except (httpx.HTTPError, ValueError):
        return "?"


def unload(client: httpx.Client, model: str) -> None:
    """Out of memory, so the first prompt loads it (Ollama's keep_alive 0)."""
    try:
        client.post(f"{settings.OLLAMA_URL}/api/generate", json={"model": model, "keep_alive": 0})
    except httpx.HTTPError:
        pass  # not loaded or not reachable: the prompt says


def show(client: httpx.Client, model: str) -> ModelInfo:
    try:
        data = client.post(f"{settings.OLLAMA_URL}/api/show", json={"model": model}).json()
    except (httpx.HTTPError, ValueError):
        return ModelInfo()
    details = data.get("details") or {}
    context = next((v for k, v in (data.get("model_info") or {}).items() if k.endswith(".context_length")), None)
    return ModelInfo(
        family=str(details.get("family") or ""),
        parameters=str(details.get("parameter_size") or ""),
        quantization=str(details.get("quantization_level") or ""),
        max_context=context if isinstance(context, int) else None,
        capabilities=[str(c) for c in data.get("capabilities") or []],
    )


def add_loaded(client: httpx.Client, model: str, info: ModelInfo) -> None:
    """Memory of the loaded model (`ollama ps`)."""
    try:
        running = client.get(f"{settings.OLLAMA_URL}/api/ps").json().get("models") or []
    except (httpx.HTTPError, ValueError):
        return
    names = {model, f"{model}:latest"}
    for entry in running:
        if entry.get("name") in names or entry.get("model") in names:
            info.loaded_bytes = entry.get("size")
            info.gpu_bytes = entry.get("size_vram")
            info.loaded_context = entry.get("context_length")
            return


# --- one prompt's numbers --------------------------------------------------------


def timings(telemetry: dict[str, Any], result: PromptResult) -> None:
    """The telemetry's sums, computed as the chat shows them
    (render_telemetry): tool phases count as tools, the rest as the model."""
    phases = telemetry.get("phases") or []
    result.load = sum(p.get("gpu_load_sec") or 0.0 for p in phases)
    result.prefill = sum(p.get("gpu_prefill_sec") or 0.0 for p in phases)
    result.generation = sum(p.get("gpu_eval_sec") or 0.0 for p in phases)
    result.prefill_tokens = sum(p.get("prompt_tokens") or 0 for p in phases)
    result.generated_tokens = sum(p.get("eval_tokens") or 0 for p in phases)
    result.rounds = [(int(p.get("prompt_tokens") or 0), float(p.get("gpu_prefill_sec") or 0.0),
                      int(p.get("eval_tokens") or 0))
                     for p in phases if "tool_execution" not in str(p.get("phase_type", ""))]
    for phase in phases:
        wall = phase.get("wall_duration") or 0.0
        if "tool_execution" in str(phase.get("phase_type", "")):
            result.tools += wall
        else:
            result.model_wall += wall
    result.total = sum(p.get("wall_duration") or 0.0 for p in phases)
    result.context = telemetry.get("current_context_tokens") or 0
    result.context_limit = telemetry.get("context_limit") or 0
    model_time = result.load + result.prefill + result.generation
    result.cloud = model_time == 0 and (result.prefill_tokens or result.generated_tokens) > 0
    used = result.model_wall if result.cloud else model_time
    result.overhead = max(0.0, result.total - used - result.tools)


def _city_of(place: str) -> str | None:
    name = place.split(",")[0].strip().lower()
    return next((city for city, names in CITIES.items() if name in names), None)


def check_calls(prompt: Prompt, calls: list[dict[str, Any]], result: PromptResult) -> None:
    """Which of the prompt's cities the turn asked the stand-in for, and what else it called."""
    places = [str(c["args"].get("place", "")) for c in calls if c["tool"] == bench_weather_tool.NAME]
    called = {p.split(",")[0].strip().lower() for p in places}
    result.places_expected = len(prompt.places)
    result.places_called = sum(1 for names in prompt.places if called & set(names))
    result.other_tools = sorted({c["tool"] for c in calls if c["tool"] != bench_weather_tool.NAME})
    result.tool_errors = sum(1 for c in calls if c["is_error"])


def check_warmest(places: list[str], answer: str, result: PromptResult) -> None:
    """The warmest city tomorrow, from the stand-in's numbers for the places
    as the model called them, named in the answer's last line (and no
    other city there)."""
    highs: dict[str, float] = {}
    for place in places:
        city = _city_of(place)
        if city:
            first_day = bench_weather_tool.daily_highs(place, 1)
            highs[city] = max(highs.get(city, -100.0), *first_day.values())
    if len(highs) < len(CITIES):
        return  # not all four looked up: no answer to check
    top = max(highs.values())
    result.warmest = sorted(city for city, high in highs.items() if high == top)
    lines = [line for line in answer.strip().splitlines() if line.strip()]
    last = lines[-1].lower() if lines else ""
    named = {city for city, names in CITIES.items() if any(re.search(rf"\b{re.escape(n)}\b", last) for n in names)}
    result.warmest_named = bool(named) and named <= set(result.warmest)


def _turn_telemetry(project: ProjectContext, session_id: str, turn_index: int) -> dict[str, Any]:
    with get_session_by_path(project.db_path) as db:
        raw = db.scalar(select(SessionTurn.telemetry_json).where(
            SessionTurn.session_id == session_id, SessionTurn.turn_index == turn_index))
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    return data.get("metrics", data) if isinstance(data, dict) else {}


def _calls(project: ProjectContext, job_id: str) -> list[dict[str, Any]]:
    with get_session_by_path(project.db_path) as db:
        rows = list(reversed(tool_calls(db, job_id=job_id)))
        return [{"tool": row.tool, "args": json.loads(row.args_json or "{}"), "is_error": row.is_error}
                for row in rows]


# --- the run ---------------------------------------------------------------------


async def bench_model(project: ProjectContext, agent: str, model: str, index: int, options: dict[str, Any],
                      cold: bool, client: httpx.Client,
                      progress: Callable[[str], None] | None = None,
                      thinking_history: bool | None = None, agent_id: str = AGENT_ID) -> ModelResult:
    """One model's two prompts; `agent_id` its own agent file, so that
    several run at once (--together)."""
    from visual_agent_forge.backend.core import agent_loader

    result = ModelResult(model=model, agent=agent, info=show(client, model))
    path = write_agent(project, agent, model, options, thinking_history, agent_id)
    result.options = agent_options(project, agent_id)
    config = agent_loader.load_from_file(path)
    result.thinking_history = thinking_history_rule.resolve(config.include_thinking_history, model)[1]
    result.expected_prompt = _expected_prompt(project, config)
    if cold and not is_cloud_model(model):
        unload(client, model)
    session_id = f"bench-{index}"
    for number, prompt in enumerate(PROMPTS, start=1):
        if progress:
            progress(f"{model} as {agent}: prompt {number}/{len(PROMPTS)}")
        outcome = PromptResult(prompt=number)
        result.prompts.append(outcome)
        job = resolve_job(project, session_id, agent_id, prompt=prompt.text)
        try:
            answer = await job_service.run_agent_worker(job)
        except Exception as err:
            outcome.error = job_service.explain_error(err) or str(err)
            result.error = outcome.error
            break
        outcome.answer = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
        timings(_turn_telemetry(project, session_id, number), outcome)
        check_calls(prompt, _calls(project, job.job_id), outcome)
        if prompt.asks_warmest:
            check_warmest(_places_of_session(project, session_id), outcome.answer, outcome)
        if number == 1:
            add_loaded(client, model, result.info)
    if cold and not is_cloud_model(model):
        unload(client, model)  # its memory free for the next model's cold start
    return result


def _expected_prompt(project: ProjectContext, config: Any) -> int:
    """About half the tokens the agent's system prompt and tool descriptions
    make by text length: a first prompt below it did not get them."""
    from visual_agent_forge.backend.services import agent_context

    try:
        _, system, schemas = agent_context.prompt_parts(project, config)
    except Exception:
        return 0
    return (len(system) + sum(len(json.dumps(schema)) for schema in schemas)) // 8


def _places_of_session(project: ProjectContext, session_id: str) -> list[str]:
    """Every place the session asked the stand-in for (the warmest city
    may have been looked up in the first prompt)."""
    with get_session_by_path(project.db_path) as db:
        rows = tool_calls(db, session_id=session_id)
        return [str(json.loads(row.args_json or "{}").get("place", "")) for row in rows
                if row.tool == bench_weather_tool.NAME]


def system_line() -> str:
    return f"{platform.system()} {platform.release()} ({platform.machine()}), Python {platform.python_version()}"


async def run(models: list[str], folder: Path, options: dict[str, Any] | None = None, cold: bool = True,
              note: str = "", progress: Callable[[str], None] | None = None,
              agents: list[str] | None = None, thinking_history: bool | None = None,
              together: bool = False) -> Bench:
    """Every model as every agent (default: vaf_default), one session each;
    with `together` then all models at once as well. ValueError for an
    agent the template does not have, or models that cannot run together."""
    from visual_agent_forge.backend.services import model_bench_together

    agents = agents or [DEFAULT_AGENT]
    for agent in agents:
        template_agent(agent)
    if together:
        await model_bench_together.check(models, agents)
    project = make_project(folder)
    with ollama_client() as client:
        bench = Bench(started=datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                      ollama_version=ollama_version(client), system=system_line(), note=note, cold=cold)
        runs = [(agent, model) for model in models for agent in agents]
        for index, (agent, model) in enumerate(runs, start=1):
            bench.results.append(await bench_model(project, agent, model, index, options or {}, cold, client,
                                                   progress, thinking_history))
        if together:
            bench.together = await model_bench_together.run_together(
                project, agents[0], models, options or {}, cold, client, progress, thinking_history,
                first_index=len(runs) + 1)
    return bench


# --- report ------------------------------------------------------------------------


def _gb(value: int | None) -> str:
    return f"{value / 1e9:.1f} GB" if value else "?"


def _cell(prompt: PromptResult, model_name: str = "") -> list[str]:
    if prompt.error:
        return ["✘ " + prompt.error[:60], "", "", "", "", "", "", ""]
    if prompt.cloud:
        # No timings: a cloud model, or a local server that sends none (Lemonade with FastFlowLM on the NPU)
        mark = "☁" if is_cloud_model(model_name) else "no timings,"
        model = [f"{mark} {prompt.model_wall:.1f} s", f"{prompt.prefill_tokens:,} in", f"{prompt.generated_tokens:,} out"]
    else:
        model = [f"{prompt.load:.1f} s",
                 f"{prompt.prefill:.1f} s · {prompt.prefill_tokens:,} @ {prompt.prefill_rate:,.0f} T/s",
                 f"{prompt.generation:.1f} s · {prompt.generated_tokens:,} @ {prompt.generation_rate:.1f} T/s"]
    places = f"{'✔' if prompt.places_called == prompt.places_expected else '✘'} " \
             f"{prompt.places_called}/{prompt.places_expected}"
    if prompt.other_tools:
        places += f" (+{', '.join(prompt.other_tools)})"
    if prompt.tool_errors:
        places += f", {prompt.tool_errors} failed"
    if prompt.warmest_named is None:
        warmest = "–" if not prompt.warmest else "?"
    else:
        warmest = ("✔ " if prompt.warmest_named else "✘ ") + "/".join(prompt.warmest)
    context = f"{prompt.context:,} / {prompt.context_limit:,}" if prompt.context_limit else f"{prompt.context:,}"
    return [*model, f"{prompt.tools:.1f} s", f"**{prompt.total:.1f} s**", context, places, warmest]


def markdown(bench: Bench) -> str:
    lines = [f"# vaf bench, {bench.started}", "",
             f"{bench.system}; Ollama {bench.ollama_version}"
             + (f"; {bench.note}" if bench.note else ""),
             "",
             ("Prompt 1 after unloading the model (cold start)" if bench.cold else
              "Prompt 1 without unloading the model first (--warm: loaded if it was, a load time shows it was not)")
             + ", prompt 2 in the same session (model loaded, the context's start cached).",
             "",
             "| Model | Agent | Prompt | Load | Prefill | Generation | Tools | Total | Context | Cities | Warmest |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for result in bench.results:
        for prompt in result.prompts:
            cells = _cell(prompt, result.model)
            lines.append(f"| {result.model} | {result.agent} | {prompt.prompt} | " + " | ".join(cells) + " |")
    agents = {result.agent: result for result in bench.results}
    lines += ["", "Agents (the project template's, with the options given):", ""]
    lines += [f"- {agent}: " + (", ".join(f"{k} {v}" for k, v in result.options.items()) or "no options")
              for agent, result in agents.items()]
    lines += ["", "Models (Ollama's show and ps; the memory is what ollama ps says, which can be several GB off "
                  "what the graphics card holds: amdgpu_top, nvidia-smi or Activity Monitor tell):", ""]
    for result in bench.results:
        info = result.info
        parts = [p for p in (info.family, info.parameters, info.quantization) if p]
        if info.capabilities:
            parts.append(", ".join(info.capabilities))
        if info.max_context:
            parts.append(f"context up to {info.max_context:,}")
        if info.loaded_bytes:
            share = info.gpu_share
            parts.append(f"loaded {_gb(info.loaded_bytes)} by ollama ps"
                         + (" (less than its weights: probably only part of it, e.g. a draft head)"
                            if _too_small(info) else "")
                         + (f", {share:.0%} on the GPU" if share is not None else ""))
        if result.thinking_history:
            # Per model, not per agent: auto decides by the model's family
            parts.append(f"thinking of earlier turns {result.thinking_history}")
        who = f"{result.model} as {result.agent}" if len(agents) > 1 else result.model
        lines.append(f"- {who}: " + ("; ".join(parts) or "no details from Ollama"))
    lines += rounds_section(bench)
    lines += notes_section(bench)
    if bench.together:
        from visual_agent_forge.backend.services import model_bench_together

        lines += model_bench_together.section(bench)
    return "\n".join(lines) + "\n"


def notes_section(bench: Bench) -> list[str]:
    """What the numbers mean when a model works differently from the rest:
    found in them, so a reader does not have to."""
    notes = []
    for result in bench.results:
        if result.error and re.search(r"memory|out of memory|OOM", result.error, re.IGNORECASE):
            ctx = result.options.get("num_ctx")
            notes.append(
                f"- {result.model}: did not fit into the memory the GPU may use"
                + (f" with num_ctx {ctx:,}" if isinstance(ctx, int) else "")
                + ": the weights plus the context's cache. Try `--num-ctx 8192`, a smaller quantization, or "
                "(shared memory, e.g. an AMD APU) a larger share of the memory for the GPU (BIOS, or the "
                "kernel's GTT limit).")
        first = next((p.rounds[0][0] for p in result.prompts if p.rounds), 0)
        tools_left_out = bool(result.expected_prompt and first and first < result.expected_prompt)
        no_calls = bool(result.prompts) and all(
            p.places_called == 0 and not p.other_tools and not p.error for p in result.prompts)
        if no_calls and not tools_left_out:
            answer = " ".join((result.prompts[0].answer or "").split())
            as_text = bool(re.search(r'<tool_call>|"name"\s*:|"arguments"\s*:|\bget_weather\w*\(', answer))
            notes.append(
                f"- {result.model}: no tool call in any prompt, though the tools were in its prompt. "
                + ("It wrote the call as text, which Ollama did not take as a tool call (the model's template "
                   "or its tool format)" if as_text else
                   "It named the tool in its answer but did not call it (it says what it would do)"
                   if bench_weather_tool.NAME in answer else "It answered without them")
                + f"; its first answer began: \"{answer[:160]}{'…' if len(answer) > 160 else ''}\"")
        if tools_left_out:
            notes.append(
                f"- {result.model}: its first prompt had {first:,} tokens, where the agent's system prompt and "
                f"tools alone make at least about {result.expected_prompt:,}: its chat template leaves the tools "
                "(and part of the system prompt) out, so it cannot call tools as an agent, whatever `ollama "
                "show` says.")
        for prompt in result.prompts:
            if note := long_answer(prompt):
                notes.append(f"- {result.model}, prompt {prompt.prompt}: {note}")
        cold = next((p.rounds[0] for p in result.prompts if p.rounds), None)
        pace = cold[0] / cold[1] if cold and cold[0] > 0 and cold[1] > 0 else None
        # One session: prompt 2's first call continues prompt 1's last, its
        # start belongs in the cache too (devstral-small-2 read it again)
        uncached = uncached_calls([r for p in result.prompts for r in p.rounds], pace) if pace else []
        if uncached:
            notes.append(
                f"- {result.model}: {len(uncached)} call(s) read the whole prompt again although it had only "
                f"grown (e.g. +{uncached[0][0]:,} tokens in {uncached[0][1]:.1f} s): Ollama did not take its "
                "start from the cache, so every tool round costs a full prefill (often the chat template puts "
                "something before the last message that changes every round).")
    return ["", "Notes:", "", *notes] if notes else []


LONG_ANSWER = 3_000  # tokens of a turn's last call: the other models wrote 300-1,000


def long_answer(prompt: PromptResult) -> str:
    """A final answer far longer than the task needs, and whether it went
    round in circles (the same line again and again)."""
    if not prompt.rounds or prompt.rounds[-1][2] < LONG_ANSWER:
        return ""
    lines = [line.strip() for line in (prompt.answer or "").splitlines() if len(line.strip()) > 20]
    top = max((lines.count(line) for line in set(lines)), default=0)
    loop = f"; one line comes {top} times: it ran in a loop" if top >= 5 else ""
    return (f"the final answer had {prompt.rounds[-1][2]:,} tokens where the others need a few hundred{loop}. "
            "A model that keeps writing costs minutes (and fills the context); the answer is in the bench's "
            "session if you want to read it.")


def uncached_calls(rounds: list[tuple[int, float, int]], pace: float | None = None) -> list[tuple[int, float]]:
    """(tokens added, seconds) of the later calls of a turn that took about
    as long as reading their whole prompt at `pace` (tokens per second):
    with the cache only the added part is read. The pace must come from a
    call that read everything, the model's very first (cold) one: a later
    turn's first call may itself come mostly from the cache (granite4.2:
    11,300 tokens in 4.3 s), and its pace would make every call after it
    look slow. Without `pace`, this turn's first call."""
    if len(rounds) < 2:
        return []
    if pace is None:
        if rounds[0][0] <= 0 or rounds[0][1] <= 0:
            return []
        pace = rounds[0][0] / rounds[0][1]
    found = []
    for (tokens, _, _), (next_tokens, next_seconds, _) in zip(rounds, rounds[1:]):
        if next_tokens > tokens and next_seconds > 1.0 and next_seconds >= 0.8 * next_tokens / pace:
            found.append((next_tokens - tokens, next_seconds))
    return found

def _too_small(info: ModelInfo) -> bool:
    """Less memory than its weights could take at 4 bits: Ollama reported a
    part (MTP models: the draft head)."""
    match = re.match(r"([\d.]+)\s*B", info.parameters or "")
    return bool(match and info.loaded_bytes and info.loaded_bytes < float(match.group(1)) * 1e9 * 0.4)


def rounds_section(bench: Bench) -> list[str]:
    """Each model call of a turn: whether Ollama took the prompt's start
    from its cache shows in the seconds, not in the tokens it reports. A
    later call shows the tokens added since the call before and their
    reading pace: a tool result of 5,700 tokens takes a slow reader long
    even from the cache (qwen3.8:27b, about 210 per second, was once read
    as having no cache)."""
    lines = ["", "Model calls per prompt (tokens of the prompt as Ollama reported them · prefill seconds · "
             "generated tokens). A later call of a turn adds its new tokens (since the call before, whose "
             "prompt and answer are in the cache) and their reading pace: close to the cold call's pace, the "
             "cache worked; far below it, the whole prompt was read again.", ""]
    for result in bench.results:
        for prompt in result.prompts:
            if prompt.rounds:
                cold = prompt.prompt == 1
                calls = "; ".join(call_text(prompt.rounds, i, cold) for i in range(len(prompt.rounds)))
                lines.append(f"- {result.model} ({result.agent}), prompt {prompt.prompt}: {calls}")
    return lines if len(lines) > 3 else []  # the heading lines alone: no calls


MIN_PACE_TOKENS = 1_000  # fewer new tokens than this: their seconds are mostly the call's fixed cost


def call_text(rounds: list[tuple[int, float, int]], index: int, cold: bool) -> str:
    """'12,600 (+5,546 new) · 26.8 s (207 new T/s) · 719': the first call
    of the bench's first prompt read everything (cold), so its pace is the
    model's reading pace; a turn's later call reads what its prompt grew by
    beyond the call before and that call's answer."""
    tokens, seconds, out = rounds[index]
    if seconds <= 0:
        return f"{tokens:,} · no timings · {out:,}"  # the server sent none
    if index == 0:
        pace = f" ({tokens / seconds:,.0f} T/s, all read)" if cold and seconds > 0 else ""
        return f"{tokens:,} · {seconds:.1f} s{pace} · {out:,}"
    before, _, answer = rounds[index - 1]
    added = tokens - before - answer
    if added <= 0 or seconds <= 0:
        return f"{tokens:,} · {seconds:.1f} s · {out:,}"
    if added < MIN_PACE_TOKENS:
        # A few tokens take a fixed moment: 62 in 0.3 s is no reading pace
        return f"{tokens:,} (+{added:,} new) · {seconds:.1f} s · {out:,}"
    return f"{tokens:,} (+{added:,} new) · {seconds:.1f} s ({added / seconds:,.0f} new T/s) · {out:,}"


def save(bench: Bench) -> Path:
    """`<data folder>/bench/<time>.md` and `.json` next to it."""
    folder = settings.DIR / settings.BENCH_DIRNAME
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    bench.path = folder / f"{stamp}.md"
    bench.path.write_text(markdown(bench), encoding="utf-8")
    bench.path.with_suffix(".json").write_text(json.dumps(bench.to_json(), ensure_ascii=False, indent=2),
                                                encoding="utf-8")
    return bench.path
