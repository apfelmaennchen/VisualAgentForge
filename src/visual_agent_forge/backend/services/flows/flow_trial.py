"""
Visual Agent Forge - Trial run of a flow draft
==============================================
The flow check reads contracts; a trial run meets the data. Build a flow
runs a draft that passed the check with example inputs, so what only shows
at run time (a field the real data does not have, a script that trips over
a record, a loop with nothing to go over) comes back as a problem and goes
into the next correction round.

What really runs: tools marked read_only (they read files, the knowledge
base, the inbox) and the draft's inline Python scripts; conditions and
loops (a loop only its first items). What does not: agent steps (no model
time: their answer is a sample in the shape of the task's output_schema, or
a text), tools that change something (a sample in the shape of their
data_note), review steps (the form's defaults, rendered as the real step
renders them), decisions (the first option) and sub-flows.

A sample whose shape is unknown stands in as a Placeholder; an error after
one may be the placeholder's, so it is a warning there, never a round of
corrections on a guess. So is a script's error when the script reads a loop
the trial cut short: comparing its few items with a full list fails only
here (qwen3.8:27b's five page texts against 24 URLs, 2026-11-26).
"""

from __future__ import annotations

import ast
import asyncio
import re
import typing
import uuid
from collections import Counter
from typing import Any

import yaml

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.flows import result_shapes
from visual_agent_forge.backend.services.flows.step_handlers.base import BaseStepHandler, FlowExecutionContext
from visual_agent_forge.backend.services.flows.step_handlers.loop_handler import LoopStepHandler
from visual_agent_forge.backend.services.flows.step_handlers.script_handler import ScriptStepHandler
from visual_agent_forge.backend.services.flows.step_handlers.tool_handler import ToolStepHandler
from visual_agent_forge.schemas.flow_runs import FlowRunState, StepRunStatus
from visual_agent_forge.schemas.flows import FlowConfig, FlowProblem, FlowStep, StepType, input_name
from visual_agent_forge.schemas.forms import form_default_text, validate_form_values

LOOP_ITEMS = 2
# A loop that keeps going past failures (on_error: collect/continue) expects
# some: more items, so a few paywalls do not leave the steps after it untried
LOOP_ITEMS_CATCHING = 5
TIMEOUT_SECONDS = 120
PREFIX = "Trial run with the example inputs: "
# In every sample the trial puts in for a model's answer (see _Sample)
SAMPLE_MARK = "(sample of "


class Placeholder(str):
    """A sample of unknown shape: any field, item or comparison works (a
    condition takes its else branch), so only the draft's own errors
    stop the trial."""

    def __getattr__(self, name: str) -> Placeholder:
        if name.startswith("__"):
            raise AttributeError(name)
        return Placeholder(f"{self}.{name}")

    def __getitem__(self, key: Any) -> Placeholder:  # type: ignore[override]
        return Placeholder(f"{self}[{key}]")

    def __iter__(self):  # type: ignore[override]
        return iter([Placeholder(f"{self}[0]")])

    def __len__(self) -> int:
        return 1

    def __lt__(self, other: Any) -> bool:
        return False

    __gt__ = __le__ = __ge__ = __lt__
    __hash__ = str.__hash__

    def strip(self, *chars: Any) -> Placeholder:  # type: ignore[override]
        # The input resolver strips results: stay a placeholder
        return self

    def __int__(self) -> int:
        return 0

    def __float__(self) -> float:
        return 0.0


def parse_inputs(text: str | dict[str, Any] | None, fields: list[Any] | None = None) -> dict[str, Any]:
    """Example inputs as the person writes them: YAML `name: value` lines,
    or just the value for the flow's first input (a path, a text)."""
    if isinstance(text, dict):
        return _by_name(text, fields)
    if not (text or "").strip():
        return {}
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        # "ziel: Prepare a workshop: a plan, …": the second colon breaks YAML
        key, sep, rest = text.strip().partition(":")
        data = {key: rest.strip()} if sep and "\n" not in text.strip() else None
    if isinstance(data, dict):
        given = _by_name(data, fields)
        names = {f.name for f in fields or []}
        # A sentence with a colon ("Prepare a workshop: a plan, …") reads as
        # a key no input has, and no name has spaces: it is the value
        # (the Hermes request's example went unused, 2026-12-06)
        sentence = len(given) == 1 and not set(given) & names and " " in str(next(iter(given))).strip()
        if not (fields and sentence):
            return given
    needed = [f.name for f in fields or [] if f.default is None]
    if fields:
        # Just a value: it is meant for the flow's first input that needs one
        # (the file), the others are reported missing if the trial needs them.
        # The builder gave the one input a default, or wrote "optional" in a
        # second one's description without `required: false`
        return {(needed or [fields[0].name])[0]: text.strip()}
    raise ValueError("write the example inputs as 'name: value' lines, one per input of the flow "
                     f"({', '.join(f.name for f in fields or []) or 'it has none'})")


def _by_name(given: dict[Any, Any], fields: list[Any] | None) -> dict[str, Any]:
    """'EMail Adresse: …' is the input named email_adresse (label "EMail
    Adresse"): the person writes the words, the flow has a name."""
    names = {f.name for f in fields or []}
    alias = {}
    for f in fields or []:
        for words in (getattr(f, "label", None), f.name):
            if words:
                alias[input_name(str(words))] = f.name
    result = {}
    for key, value in given.items():
        key = str(key)
        result[key if key in names else alias.get(input_name(key), key)] = value
    return result


def sample_of_schema(schema: Any, label: str) -> Any:
    """A value in the shape of a JSON schema: numbers 0, booleans false,
    one item per array, texts saying whose sample they are."""
    kind = schema.get("type") if isinstance(schema, dict) else None
    if kind == "object" and isinstance(schema.get("properties"), dict):
        return {name: sample_of_schema(prop, f"{label}.{name}") for name, prop in schema["properties"].items()}
    if kind == "array":
        return [sample_of_schema(schema.get("items"), f"{label}[0]")]
    if kind in ("number", "integer"):
        return 0
    if kind == "boolean":
        return False
    if isinstance(schema, dict) and schema.get("enum"):
        return schema["enum"][0]
    return f"({label})" if kind == "string" else Placeholder(f"({label})")


def sample_of_shape(shape: result_shapes.Shape | None, label: str) -> Any:
    """A value in the shape of a data_note; None when it is unknown."""
    if shape is None:
        return None
    if shape == result_shapes.TEXT_SHAPE:
        return f"({label})"
    if shape == result_shapes.LIST_SHAPE:
        return [Placeholder(f"({label}[0])")]
    sample: dict[str, Any] = {}
    for name, items in shape.items():
        if name == result_shapes.OPEN or name.startswith("?"):
            continue
        sample[name] = [sample_of_shape(items, f"{label}.{name}[0]")] if isinstance(items, dict) \
            else Placeholder(f"({label}.{name})")
    return sample


class _Trial:
    """What the trial's handlers share: the drafted tasks, and the steps a
    sample of unknown shape stood in for."""

    def __init__(self, tasks: dict[str, Any], project: ProjectContext) -> None:
        self.tasks, self.project = tasks, project
        self.guessed: list[str] = []
        self.empty_loops: list[str] = []
        # What ran for real and what a sample stood in for, for the summary
        self.ran: Counter[str] = Counter()
        self.sampled: Counter[str] = Counter()
        self.cut_loops = 0
        # Loops (by path) whose on_error keeps failed items; failures inside
        # them are the flow working as written, not problems
        self.catching: set[str] = set()
        self.collected: Counter[str] = Counter()
        # Loops cut short, by step id: (items kept, items it had); and the
        # scripts that read one, with the loop they read
        self.cut: dict[str, tuple[int, int]] = {}
        self.reads_cut: dict[str, str] = {}
        # Tool steps whose text argument got a whole record, by step id
        self.wrong_shapes: dict[str, str] = {}
        # Scripts that made an empty list out of a list with real items, by
        # step id: (items they got, the empty fields: '' for the result itself)
        self.emptied: dict[str, tuple[int, set[str]]] = {}
        # Loops left with nothing by such a script: (path, script, items)
        self.emptied_loops: list[tuple[str, str, int]] = []

    def task(self, task_id: str | None) -> Any:
        from visual_agent_forge.backend.core import task_loader

        if task_id in self.tasks:
            return self.tasks[task_id]
        try:
            return task_loader.load_from_file(task_loader.task_file(self.project.tasks_dir, task_id or ""))
        except Exception:
            return None

    def guess(self, step: FlowStep, value: Any) -> Any:
        if value is None:
            self.guessed.append(step.id)
            return Placeholder(f"(result of step '{step.id}')")
        return value


class _Sample(BaseStepHandler):
    def __init__(self, trial: _Trial) -> None:
        self.trial = trial

    async def execute(self, step: FlowStep, step_index: int, context: FlowExecutionContext,
                      resolved_inputs: dict[str, Any]) -> Any:
        self.trial.sampled[step.id] += 1
        if step.type is StepType.HITL:
            return self.trial.guess(step, _review_answer(step, context, resolved_inputs))
        return self.trial.guess(step, self.sample(step))

    def sample(self, step: FlowStep) -> Any:
        label = f"sample of step '{step.id}'"
        if step.type is StepType.AGENT:
            task = self.trial.task(step.task_id)
            schema = getattr(task, "output_schema", None)
            if isinstance(schema, dict) and schema.get("type") == "object":
                return sample_of_schema(schema, label)
            return f"(answer of agent step '{step.id}')"
        if step.type is StepType.DECISION:
            return {name: _decision_sample(q) for name, q in (step.questions or {}).items()}
        return None  # a sub-flow: unknown


class _Tool(_Sample):
    """Read-only tools run; the others give a sample of their data_note."""

    def __init__(self, trial: _Trial) -> None:
        super().__init__(trial)
        self.real = ToolStepHandler()

    async def execute(self, step: FlowStep, step_index: int, context: FlowExecutionContext,
                      resolved_inputs: dict[str, Any]) -> Any:
        from visual_agent_forge.backend.forge.tools import get_all_tools_map

        tool = get_all_tools_map().get(step.tool or "")
        wrong = _record_for_text(tool, step, resolved_inputs)
        if wrong:
            # The flow's own mistake, also inside a loop whose on_error keeps
            # failures: every item would fail the same way
            self.trial.wrong_shapes.setdefault(step.id, wrong)
            raise ValueError(wrong)
        if tool is not None and getattr(tool, "read_only", False):
            self.trial.ran[str(step.tool)] += 1
            return await self.real.execute(step, step_index, context, resolved_inputs)
        self.trial.sampled[step.id] += 1
        shape = result_shapes.tool_shape(tool, step.inputs or {})
        return self.trial.guess(step, sample_of_shape(shape, f"what '{step.tool}' would give"))


class _Script(_Sample):
    """The draft's inline Python runs; a command or a file in scripts/ does not."""

    def __init__(self, trial: _Trial) -> None:
        super().__init__(trial)
        self.real = ScriptStepHandler()

    async def execute(self, step: FlowStep, step_index: int, context: FlowExecutionContext,
                      resolved_inputs: dict[str, Any]) -> Any:
        if (step.script or "") in (context.flow_config.inline_scripts or {}):
            self.trial.ran[f"script {step.script}"] += 1
            written = str(step.inputs or "")
            loop = next((loop for loop in self.trial.cut if re.search(rf"steps\.{re.escape(loop)}\b", written)), None)
            if loop:
                self.trial.reads_cut[step.id] = loop
            result = await self.real.execute(step, step_index, context, resolved_inputs)
            self._note_emptied(step, resolved_inputs, result)
            return result
        self.trial.sampled[step.id] += 1
        return self.trial.guess(step, None)


    def _note_emptied(self, step: FlowStep, inputs: dict[str, Any], result: Any) -> None:
        """A script that got a list of texts and gave an empty one: a filter
        testing for a record where the step before gives text (qwen4 and
        qwen3.8:27b dropped every page that was not a dict, while
        scrape_website gives the text itself). A filter over records by
        their values (no unpaid invoice in the examples) may well keep
        nothing, and stays a hint. The loop that then has nothing to go over
        says which."""
        real = max((sum(1 for item in value if isinstance(item, str) and item.strip())
                    for value in inputs.values() if isinstance(value, list)), default=0)
        if not real:
            return
        empty = {""} if result == [] else (
            {key for key, value in result.items() if value == []} if isinstance(result, dict) else set())
        if empty:
            self.trial.emptied[step.id] = (real, empty)


class _Loop(LoopStepHandler):
    """Only the first items: the trial is about the shape of the data."""

    def __init__(self, trial: _Trial, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.trial = trial

    def _resolve_items(self, step: FlowStep, context: FlowExecutionContext,
                       resolved_inputs: dict[str, Any]) -> list[Any]:
        items = super()._resolve_items(step, context, resolved_inputs)
        path = context.path_for(step.id)
        if not items:
            source = re.search(r"steps\.(\w+)(?:\.(\w+))?", str(step.loop_over or step.over or ""))
            emptied = self.trial.emptied.get(source.group(1)) if source else None
            if source and emptied and (source.group(2) or "") in emptied[1]:
                self.trial.emptied_loops.append((path, source.group(1), emptied[0]))
            else:
                self.trial.empty_loops.append(path)
        limit = LOOP_ITEMS
        if step.on_error != "fail":
            self.trial.catching.add(path)
            limit = LOOP_ITEMS_CATCHING
        if len(items) > limit:
            self.trial.cut_loops += 1
            self.trial.cut[step.id] = (limit, len(items))
        return items[:limit]


def _text_params(tool: Any) -> set[str]:
    """The tool's arguments that take text (str, or str or None)."""
    model = getattr(tool, "args_model", None)
    names = set()
    for name, field in (getattr(model, "model_fields", None) or {}).items():
        kinds = set(typing.get_args(field.annotation)) or {field.annotation}
        if str in kinds and not kinds - {str, type(None)}:
            names.add(name)
    return names


def _record_for_text(tool: Any, step: FlowStep, resolved: dict[str, Any]) -> str | None:
    """A text argument that got a whole record ({'url': …, 'title': …} for
    a URL): a loop variable taken for one of its fields. On real pages
    every item fails the same way, and the failures a loop's on_error keeps
    looked like a site's trouble (qwen3.8:27b passed each hit as the URL,
    2026-11-27)."""
    for name in sorted(_text_params(tool) & set(resolved)):
        value = resolved[name]
        if isinstance(value, str) and re.match(r"^\s*\{\s*['\"][^'\"]+['\"]\s*:", value):
            try:
                value = ast.literal_eval(value.strip())
            except (ValueError, SyntaxError):
                continue
        if isinstance(value, dict) and value:
            written = str((step.inputs or {}).get(name, "")).strip()
            inner = re.fullmatch(r"\{\{\s*([\w.]+)\s*\}\}", written)
            fields = ", ".join(map(str, list(value)[:6]))
            # The field named like the argument ('url' for url) is the likely one
            field = name if name in value else list(value)[0]
            hint = (f" Take the field you mean, e.g. {{{{ {inner.group(1)}.{field} }}}}." if inner else "")
            return (f"'{name}' of '{step.tool}' takes text, but got a whole record (fields: {fields}) from "
                    f"'{written}'.{hint}")
    return None


def _review_answer(step: FlowStep, context: FlowExecutionContext, resolved_inputs: dict[str, Any]) -> Any:
    """A review answered with its form's defaults as the person sees them:
    rendered like the real step renders them ('{{ steps.format }}' is the
    list the step before made, not that text, which a script reading the
    answer then failed on: inkling-2-mini, 2026-11-27), and read back like
    a real answer (a list field's lines a list)."""
    from visual_agent_forge.backend.services.flows.input_resolver_service import InputResolverService

    resolver = InputResolverService()
    jinja = resolver.build_context(context.scope_results, {**context.scope_inputs, **resolved_inputs})
    fields = []
    for field in step.form or []:
        default = field.default
        if default is not None:
            try:
                default = resolver.resolve_value(default, jinja, f"form.{field.name}")
            except Exception:
                pass  # a default that does not render: the real step would say so, the sample stays
            # as the form shows it: a JSON text rendered into a list goes back
            # to the textarea as JSON, not one Python repr per line
            # (inkling-2-mini's parse script failed on that, 2026-11-27)
            default = form_default_text(field.type.value, default)
        items = field.items
        if items is not None:
            try:
                items = resolver.resolve_value(items, jinja, f"form.{field.name}.items")
            except Exception:
                pass
        fields.append(field.model_copy(update={"default": default, "items": items}))
    values = {field.name: _form_sample(field) for field in fields}
    try:
        return validate_form_values(fields, values, use_defaults=True)
    except Exception:
        return values


def _form_sample(field: Any) -> Any:
    if field.default is not None:
        return field.default
    if field.options:
        return field.options[0]
    return {"bool": False, "number": 0, "list": [], "checklist": []}.get(field.type, f"(answer to '{field.name}')")


def _decision_sample(question: Any) -> dict[str, Any]:
    criteria = question.criteria or []
    options = list(criteria) if criteria else ["(option)"]
    if question.type == "yes_no":
        return {"yes": True, "probability": 1.0, "confidence": 1.0}
    if question.type == "score":
        return {"score": 0, "level": options[0], "confidence": 1.0, "probabilities": {options[0]: 1.0}}
    return {"choice": options[0], "probability": 1.0, "confidence": 1.0, "probabilities": {options[0]: 1.0}}


async def try_draft(config: FlowConfig, project: ProjectContext, session_id: str,
                    example_inputs: str | dict[str, Any],
                    tasks: dict[str, Any], summary: list[str] | None = None) -> list[FlowProblem]:
    """Runs the draft with the example inputs; its failures as problems.
    `summary` gets one line on what ran (a trial without problems says
    nothing otherwise, and one cannot tell it ran)."""
    from visual_agent_forge.backend.services.flows.flow_executor_service import FlowExecutorService

    try:
        given = parse_inputs(example_inputs, config.inputs)
        declared = {f.name for f in config.inputs or []}
        inputs = validate_form_values(config.inputs or [], {k: v for k, v in given.items() if k in declared},
                                      use_defaults=True)
    except Exception as exc:
        shown = str(example_inputs).strip().replace("\n", " / ")[:120]
        return [FlowProblem(severity="warning", message=f"{PREFIX}not started: {exc} (given: '{shown}')",
                            field="inputs")]

    trial = _Trial(tasks, project)
    executor = FlowExecutorService()
    sample = _Sample(trial)
    for kind in (StepType.AGENT, StepType.HITL, StepType.DECISION, StepType.FLOW):
        executor.register_custom_handler(kind, sample)
    executor.register_custom_handler(StepType.TOOL, _Tool(trial))
    executor.register_custom_handler(StepType.SCRIPT, _Script(trial))
    executor.register_custom_handler(StepType.LOOP, _Loop(
        trial, dispatcher=executor.dispatcher, input_resolver=executor.input_resolver))
    run = FlowRunState(execution_id=f"trial-{uuid.uuid4().hex[:8]}", flow_id=config.id,
                       session_id=session_id, inputs=inputs)
    try:
        await asyncio.wait_for(executor.execute(run, config, project), TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        return [FlowProblem(severity="warning", message=f"{PREFIX}stopped after {TIMEOUT_SECONDS} s; "
                            "the steps up to there ran without errors.")]
    except Exception as exc:  # defensive: the check must not fail with the trial
        logger.warning(f"Trial run of '{config.id}' crashed: {exc}", exc_info=True)
        return [FlowProblem(severity="warning", message=f"{PREFIX}could not run: {exc}")]
    problems = _problems(run, trial)
    if summary is not None:
        data = data_line(run)
        summary.append(summary_line(trial) + (f" {data}" if data else ""))
    return problems


def data_line(run: FlowRunState) -> str:
    """How many items each step gave in the trial, for the person: a filter
    that dropped every page showed as "0 errors, 1 hint" (qwen4, 2026-12-05),
    while the trial knew "6 in, 0 out". Lists and the list fields of a
    result count; text and single values are left out. Steps inside a loop
    are counted by their loop."""
    parts = []
    for state in run.steps.values():
        if "[" in state.path or state.status is not StepRunStatus.COMPLETED:
            continue
        counted = _counted(state.result)
        if counted:
            parts.append(f"{state.path} {counted}")
    return ("Items per step: " + "; ".join(parts) + ".") if parts else ""


def _counted(result: Any) -> str:
    if isinstance(result, list):
        failed = sum(1 for item in result if isinstance(item, dict) and "error" in item)
        return f"{len(result)}" + (f" ({failed} failed)" if failed else "")
    if isinstance(result, dict):
        fields = [f"{key} {len(value)}" for key, value in result.items() if isinstance(value, list)]
        return ", ".join(fields)
    return ""


def summary_line(trial: _Trial) -> str:
    def counted(counter: Counter[str]) -> str:
        return ", ".join(f"{name} × {n}" if n > 1 else name for name, n in counter.items())

    parts = [f"ran for real: {counted(trial.ran)}" if trial.ran else "nothing ran for real"]
    if trial.sampled:
        parts.append(f"samples for: {counted(trial.sampled)}")
    if trial.collected:
        parts.append(f"failed and kept as error entries by the loop's on_error: {counted(trial.collected)}")
    if trial.cut_loops:
        parts.append(f"loops on their first {LOOP_ITEMS} items ({LOOP_ITEMS_CATCHING} where on_error keeps "
                     "failures)" if trial.catching else f"loops on their first {LOOP_ITEMS} items")
    return "Trial run with the example inputs: " + "; ".join(parts) + "."


def _problems(run: FlowRunState, trial: _Trial) -> list[FlowProblem]:
    # An error after a sample of unknown shape may be the sample's
    severity = "warning" if trial.guessed else "error"
    guessed = (f" Samples stood in for {', '.join(repr(s) for s in trial.guessed)} (not run in a trial): "
               "if the error comes from them, a real run will tell.") if trial.guessed else ""
    problems = []
    reported: set[str] = set()
    for state in run.steps.values():
        if state.status is StepRunStatus.FAILED and state.error and not _has_failed_child(run, state.path):
            if state.step_id in trial.wrong_shapes:
                if state.step_id not in reported:
                    reported.add(state.step_id)
                    problems.append(FlowProblem(severity="error", step_id=state.step_id,
                                                message=f"{PREFIX}step '{state.path}': {trial.wrong_shapes[state.step_id]}"))
                continue
            if any(state.path.startswith(f"{loop}[") for loop in trial.catching):
                # A paywall in a loop with on_error: collect: handled as written
                trial.collected[state.step_id] += 1
                continue
            loop = trial.reads_cut.get(state.step_id)
            if loop:
                kept, total = trial.cut[loop]
                problems.append(FlowProblem(
                    severity="warning", step_id=state.step_id,
                    message=f"{PREFIX}step '{state.path}' failed: {state.error.splitlines()[0][:400]} The trial ran "
                            f"loop '{loop}' on its first {kept} of {total} items; a real run gives this script all "
                            "of them. If it fails only for that (a count compared with a full list), keep it."))
                continue
            if SAMPLE_MARK in state.error:
                # A check between fields of a model's answer (ids that must
                # match, a date to parse) cannot hold for samples; as an
                # error a round loosened a right check (qwen3.8:27b dropped
                # unknown dependencies silently instead, 2026-12-06)
                problems.append(FlowProblem(
                    severity="warning", step_id=state.step_id,
                    message=f"{PREFIX}step '{state.path}' failed on a sample: "
                            f"{state.error.splitlines()[0][:400]} The trial put samples in for the answers of "
                            "models (texts like '(sample of step …)'); they cannot meet checks between their "
                            "fields. If the check is right for real answers, keep it as it is: do not loosen it "
                            "for the trial."))
                continue
            problems.append(FlowProblem(
                severity=severity, step_id=state.step_id,
                message=f"{PREFIX}step '{state.path}' failed: {state.error.splitlines()[0][:400]}{guessed}"))
    for path, script, count in trial.emptied_loops:
        problems.append(FlowProblem(
            severity="error", step_id=path.split("[")[0].split(".")[-1],
            message=f"{PREFIX}loop '{path}' had nothing to go over: script '{script}' made an empty list out "
                    f"of the {count} texts it got. A filter that drops every text usually tests for a record "
                    "(isinstance(x, dict), x['text']) where the step before gives the text itself, as "
                    "scrape_website and read_file do (a loop's items are its last step's results). If these "
                    "examples truly have nothing to keep, say so in your answer."))
    for path in trial.empty_loops:
        problems.append(FlowProblem(
            severity="warning", step_id=path.split("[")[0].split(".")[-1],
            message=f"{PREFIX}loop '{path}' had nothing to go over, so its steps were not tried: is that "
                    "right for these inputs, or does it go over the wrong list?"))
    return problems


def _has_failed_child(run: FlowRunState, path: str) -> bool:
    """A loop or condition fails with its step: name the innermost one."""
    return any(other.path != path and other.path.startswith(path) and other.status is StepRunStatus.FAILED
               for other in run.steps.values())
