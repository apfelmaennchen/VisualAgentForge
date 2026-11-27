"""
Visual Agent Forge - Flow Consistency Check
===========================================
Finds variable-mapping mistakes in a flow *before* it runs, so they surface
in the editor and block a run instead of failing halfway through (after
earlier steps already spent LLM time).

What is checked, mirroring the runtime behaviour:
- agent steps: agent/task files exist; every variable the task prompt uses
  (StrictUndefined at render time) and every declared input_variable is
  mapped in the step's inputs; inputs the task does not use are hinted
- inline script steps: the function exists; its required parameters are
  mapped, and no input is passed that it cannot accept (it is called with
  fn(**inputs))
- references in input values and loop targets:
  - {{ steps.<id> }} must be an earlier step in the same or an enclosing
    scope (later steps and steps inside other loops have no result yet)
  - {{ steps.<id>.<field> }} is compared with the task's output_schema
  - {{ inputs.<name> }} / bare names: when run inputs are given they must be
    provided; bare names may also be loop variables
- condition steps: the condition's references; both branches are checked
  like a nested block (branch results are not visible after the condition)
- Decision steps: references in state and the questions; later
  {{ steps.<decision>.<question> }} are compared with the question names
- HITL steps: references in message, show and form defaults; later
  {{ steps.<hitl>.<field> }} are compared with the form fields
- flow steps (and loops with flow_ref): the flow exists and is not the flow
  itself; its required declared inputs are mapped and no unknown input is
  passed (a loop passes the item and its own inputs)
- Jinja syntax errors

Unknown names (agent, task, tool, argument, step) come with the closest
known one or the list, so whoever fixes the flow (a person, or the builder
agent through check_flow_draft) does not have to look them up.
check_text also reports what the editor shows on its own (YAML and schema
errors) and takes the tasks and agents a draft brings along as existing:
their files are checked too, and the steps' inputs against the tasks.
"""

from __future__ import annotations

import ast
import difflib
import json
import re
import types
import typing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from jinja2 import TemplateSyntaxError, meta
from pydantic import ValidationError
from jinja2.sandbox import SandboxedEnvironment

from visual_agent_forge.backend.core import agent_loader, task_loader
from visual_agent_forge.backend.core.frontmatter import frontmatter_parts, repair_colon_values
from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderService
from visual_agent_forge.backend.services.flows import result_shapes, script_escapes, script_runner, trigger_schedule
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.schemas.task_files import TaskConfig
from visual_agent_forge.config import settings
from visual_agent_forge.schemas.files import definition_slug
from visual_agent_forge.schemas.flows import MAIL_INPUTS, FlowConfig, FlowProblem, FlowStep, input_name, validate_form_values
from visual_agent_forge.schemas.models import CLOUD_SETTING, cloud_allowed, is_cloud_model

_ENV = SandboxedEnvironment()
# steps.<id>[.<field>] and inputs.<name> (also steps['id'] is rare; not covered)
_STEPS_REF = re.compile(r"\bsteps\.(\w+)(?:\.(\w+))?")
_INPUTS_REF = re.compile(r"\b(?:inputs|initial_inputs)\.(\w+)")
# What a trigger's input templates can refer to, for the hint of a missing input
TEMPLATE_EXAMPLE = {"watch": "{{ data.x }}", "webhook": "{{ body.x }}", "after": "{{ run.output }}",
                    "knowledge": "{{ file.path }}"}
# What a loop's `loop` helper holds (loop_handler), and what models write
# for the item because other flow tools have it so
LOOP_HELPER_FIELDS = ("index", "index0", "total", "is_first", "is_last")
ITEM_GUESSES = {"item", "value", "element", "current", "data", "row", "entry"}

_BUILTIN_NAMES = {"steps", "inputs", "initial_inputs", "loop", "range", "dict", "lipsum", "cycler", "joiner", "namespace"}



# Words with which an input's label or description says it may stay empty
OPTIONAL_WORDS = ("optional", "leave empty", "leave it empty", "may stay empty", "can stay empty",
                  "kann leer", "leer lassen", "darf leer")

class _ReadArgs(dict):
    """The step's arguments, noting which ones an approval rule reads."""

    def __init__(self, values: dict[str, Any]) -> None:
        super().__init__(values)
        self.read: set[str] = set()

    def get(self, key: Any, default: Any = None) -> Any:
        self.read.add(key)
        return super().get(key, default)

    def __getitem__(self, key: Any) -> Any:
        self.read.add(key)
        return super().__getitem__(key)


def _is_template(value: Any) -> bool:
    if isinstance(value, str):
        return "{{" in value or "{%" in value
    if isinstance(value, dict):
        return any(_is_template(v) for v in value.values())
    if isinstance(value, list):
        return any(_is_template(v) for v in value)
    return False


def _approval_needed(flag: Any, inputs: dict[str, Any]) -> bool | None:
    """Whether a call with these arguments waits for approval: True/False
    when the rule reads only arguments written into the flow (e.g. flag
    '\\Answered', method 'GET'); None when it depends on a value known only
    at run time (a template), or the rule cannot tell."""
    if not callable(flag):
        return bool(flag)
    args = _ReadArgs(inputs)
    try:
        needed = bool(flag(args))
    except Exception:
        return None
    if any(_is_template(inputs.get(name)) for name in args.read):
        return None
    return needed


@dataclass
class _Scope:
    earlier_steps: dict[str, FlowStep] = field(default_factory=dict)
    loop_vars: set[str] = field(default_factory=set)
    # A loop's item variable -> the shape of the records it goes over
    item_fields: dict[str, Any] = field(default_factory=dict)
    # The innermost loop's item variable (None outside a loop): named when a
    # value reaches for `loop.item`, as other flow tools write it
    item_var: str | None = None


class FlowChecker:
    def __init__(self, flow: FlowConfig, project: ProjectContext, inputs: dict[str, Any] | None,
                 new_tasks: set[str] | None = None, new_agents: set[str] | None = None):
        self.flow = flow
        self._escapes_checked: set[str] = set()  # code blocks checked for doubled backslashes
        # Tasks a draft brings along (not saved yet): they exist, their
        # variables are checked once they are saved
        self.new_tasks = new_tasks or set()
        self.new_agents = new_agents or set()
        # The names of the files a draft brings, by kind: for a reference
        # that matches none of them
        self.drafted: dict[str, list[str]] = {"task": [], "agent": []}
        self.project = project
        self.project_dir = Path(project.path)
        self.inputs = inputs
        # Declared flow inputs (the start form); empty = undeclared flow
        self.declared = {field.name for field in flow.inputs}
        self._used_inputs: set[str] = set()
        self.problems: list[FlowProblem] = []
        self._tasks: dict[str, TaskConfig | None] = {}

    # --- entry ---------------------------------------------------------------

    def run(self) -> list[FlowProblem]:
        self._check_steps(self.flow.steps, (), _Scope())
        self._check_review_answers()
        self._check_output()
        self._check_triggers()
        for where in self.flow._duplicate_keys:
            self._add("warning", f"'{where}' is written twice: YAML keeps only the lower one, the upper is "
                      "ignored. Remove one of them.", field_name=where)
        for item in self.flow.inputs:
            if not _IDENTIFIER.match(item.name):
                self._add("error", f"Flow input '{item.name}': a name is letters, digits and _ (steps write "
                          f"it as {{{{ inputs.<name> }}}}). Name it '{_identifier(item.name)}' and put the words "
                          f"in its label: `label: \"{item.name}\"`.", field_name=f"inputs.{item.name}")
                continue
            said = f"{item.label or ''} {item.description or ''}".lower()
            if (item.required and item.type.value != "bool" and item.default in (None, "")
                    and any(word in said for word in OPTIONAL_WORDS)):
                # A builder wrote "Paper query (optional)" without required:
                # an input is required unless the file says otherwise
                self._add(
                    "error",
                    f"Flow input '{item.name}' says it is optional but is required (inputs are, unless "
                    "`required: false`), so the start refuses it empty. Add `required: false`.",
                    field_name=f"inputs.{item.name}",
                )
            elif item.required and item.type.value != "bool" and item.default == "":
                # qwen3.8 wrote 'can stay empty' in the description and
                # default: "", which the start form refuses as missing
                self._add(
                    "error",
                    f"Flow input '{item.name}' has the empty default \"\" but is required, so the start "
                    "refuses it empty. If it may stay empty, add `required: false`.",
                    field_name=f"inputs.{item.name}",
                )
            if item.name not in self._used_inputs:
                self._add(
                    "warning",
                    f"Flow input '{item.name}' is declared but no step uses it "
                    f"(reference it as {{{{ inputs.{item.name} }}}}).",
                    field_name=f"inputs.{item.name}",
                )
        return self.problems

    def _check_review_answers(self) -> None:
        """A review's answer that no step reads changes nothing: the list
        the reviewer edits is not the one that is added, the cancel button
        runs the same steps as OK. The check passes such a flow, so builders
        wrote them (and the trial cannot see it: samples answer the review).
        A review whose result is a loop's, a condition's or the flow's result
        is read by whoever reads that."""
        everything = json.dumps(self.flow.model_dump(mode="json"), ensure_ascii=False)
        conditions: list[str] = []
        reviews: list[tuple[FlowStep, tuple[int | str, ...]]] = []

        def walk(steps: list[FlowStep] | None, prefix: tuple[int | str, ...], carried: bool) -> None:
            for index, step in enumerate(steps or []):
                path = prefix + (index,)
                last = carried and index == len(steps) - 1
                if step.type.value == "hitl" and step.form and not last:
                    reviews.append((step, path))
                if step.type.value == "condition":
                    conditions.append(json.dumps([step.condition, step.inputs], ensure_ascii=False))
                # A loop's result is its last step's per item, a condition's
                # its branch's last step's
                walk(step.steps, path, True)
                walk(step.then_steps, path + ("then",), True)
                walk(step.else_steps, path + ("else",), True)

        walk(self.flow.steps, (), not (self.flow.output or "").strip())
        for step, path in reviews:
            sid = re.escape(step.id)
            whole = re.compile(rf"steps\.{sid}(?![\w.\[])|^{sid}$")
            if whole.search(everything) or whole.search((self.flow.output or "").strip()):
                continue  # the whole answer is passed on
            for form_field in step.form:
                read = re.compile(rf"steps\.{sid}(\.|\[['\"]){re.escape(form_field.name)}\b")
                reference = f"{{{{ steps.{step.id}.{form_field.name} }}}}"
                if not read.search(everything):
                    self._add("warning",
                              f"Review '{step.id}': no step reads its field '{form_field.name}', so what the "
                              f"reviewer enters there changes nothing. Use {reference} where it matters "
                              f"(a loop over it, a condition on it, a step's input), or leave the field out.",
                              step, path, f"form.{form_field.name}")
                elif (form_field.type.value == "buttons" and len(form_field.options) > 1
                      and not any(read.search(text) for text in conditions)):
                    first = form_field.options[0]
                    self._add("warning",
                              f"Review '{step.id}': no condition reads the button clicked "
                              f"({', '.join(form_field.options)}), so every button runs the same steps. "
                              f"Put the steps that follow under a condition, e.g. "
                              f"condition: steps.{step.id}.{form_field.name} == '{first}' with them under then.",
                              step, path, f"form.{form_field.name}")

    def _check_output(self) -> None:
        """`output:` names a top-level step or is an expression on the
        results of the top-level steps (all of them have run by then)."""
        declared = (self.flow.output or "").strip()
        if not declared:
            return
        top_level = {step.id: step for step in self.flow.steps}
        if "{{" not in declared and re.fullmatch(r"[A-Za-z_][\w-]*", declared):
            if declared not in top_level:
                # A field of a step's result is what models usually mean
                owners = [sid for sid, step in top_level.items()
                          if (self._shape(step) or {}).get(declared, "absent") != "absent"]
                hint = (f" '{declared}' is a field of the result of step '{owners[-1]}': write "
                        f"output: \"{{{{ steps.{owners[-1]}.{declared} }}}}\" (or output: {owners[-1]})."
                        if owners else _hint(declared, list(top_level), show_all=False))
                self._add(
                    "error",
                    f"output: '{declared}' is not a top-level step "
                    f"({', '.join(top_level) or 'no steps'}).{hint}",
                    field_name="output",
                )
            return
        expression = declared if "{{" in declared else f"{{{{ {declared} }}}}"
        self._check_value(expression, None, (), "output", _Scope(earlier_steps=top_level))

    def _check_triggers(self) -> None:
        """A schedule must parse, and the inputs a trigger starts the flow
        with must pass the start form: nobody is there to correct them."""
        for trigger in self.flow.triggers:
            where = f"triggers.{trigger.id}"
            if trigger.schedule:
                try:
                    trigger_schedule.cron_trigger(trigger.schedule)
                except ValueError as err:
                    self._add("error", f"Trigger '{trigger.id}': schedule {err}", field_name=f"{where}.schedule")
            if trigger.watch:
                self._check_watch(trigger, where)
                continue
            if trigger.webhook:
                self._check_webhook(trigger, where)
                continue
            if trigger.after:
                self._check_after(trigger, where)
                continue
            if trigger.knowledge:
                if trigger.knowledge != "." and not (Path(self.project.knowledge_dir) / trigger.knowledge).is_dir():
                    self._add("warning", f"Trigger '{trigger.id}': there is no folder '{trigger.knowledge}' in the "
                              "knowledge base (yet).", field_name=f"{where}.knowledge")
                self._check_input_names(trigger, where)
                continue
            inputs = dict(trigger.inputs)
            if trigger.folder:
                if self.flow.inputs and trigger.input not in self.declared:
                    self._add(
                        "error",
                        f"Trigger '{trigger.id}' passes the file name as input '{trigger.input}': "
                        f"declare it in the flow's inputs (or set 'input:' to one that is).",
                        field_name=f"{where}.input",
                    )
                    continue
                inputs[trigger.input] = "example.pdf"
            if trigger.mail:
                if not trigger.sender_list and not _has_review(self.flow.steps):
                    self._add(
                        "warning",
                        f"Trigger '{trigger.id}': anyone who writes to this mail folder starts the flow, and no "
                        "review step stops it: the mail decides what its agents do. `senders: you@example.com` "
                        "lets only those senders in, each proven by a DKIM signature.",
                        field_name=f"{where}.mail",
                    )
                if self.flow.inputs and not self.declared & set(MAIL_INPUTS):
                    self._add(
                        "error",
                        f"Trigger '{trigger.id}' hands its runs the mail, but the flow declares none of its "
                        f"inputs: declare the ones it needs ({', '.join(MAIL_INPUTS)}).",
                        field_name=f"{where}.mail",
                    )
                    continue
                sample = {"email_id": "42", "mail_folder": trigger.mail, "sender": "anna@example.com",
                          "to": "me@example.com", "subject": "Invoice", "date": "Mon, 21 Sep 2026",
                          "body": "Hello", "attachments": ["invoice.pdf"]}
                inputs.update({k: v for k, v in sample.items() if not self.declared or k in self.declared})
                missing = [n for n in ("IMAP_SERVER", "IMAP_USER", "IMAP_PASSWORD") if not self.project.get_env(n)]
                if missing:
                    self._add("warning", f"Trigger '{trigger.id}': " + self.project.missing_env_message(
                        "IMAP", missing, "IMAP_"), field_name=f"{where}.mail")
            if self.flow.inputs:
                try:
                    validate_form_values(self.flow.inputs, inputs, use_defaults=True)
                except ValueError as err:
                    self._add("error", f"Trigger '{trigger.id}': inputs: {err}", field_name=f"{where}.inputs")

    def _check_watch(self, trigger: Any, where: str) -> None:
        """The tool may be called unattended, the expressions parse, and the
        inputs name declared fields (their values come from the look, so
        their types are checked when it fires)."""
        from visual_agent_forge.backend.services.flows import trigger_watch

        spec = trigger.watch
        try:
            trigger_watch.check_tool(trigger)
        except ValueError as err:
            self._add("error", f"Trigger '{trigger.id}': {err}", field_name=f"{where}.watch.tool")
        for name in ("when", "items", "once_per"):
            expression = getattr(spec, name)
            if not expression:
                continue
            source = expression.strip().removeprefix("{{").removesuffix("}}")
            try:
                _ENV.compile_expression(source)
            except TemplateSyntaxError as err:
                self._add("error", f"Trigger '{trigger.id}': watch.{name}: {err}", field_name=f"{where}.watch.{name}")
        self._check_input_names(trigger, where)

    def _check_webhook(self, trigger: Any, where: str) -> None:
        """Input names; with an example body the inputs are filled from it
        and checked like the start form."""
        from visual_agent_forge.backend.services.flows import trigger_webhook

        spec = trigger.webhook
        if spec.once_per:
            try:
                _ENV.compile_expression(spec.once_per.strip().removeprefix("{{").removesuffix("}}"))
            except TemplateSyntaxError as err:
                self._add("error", f"Trigger '{trigger.id}': webhook.once_per: {err}",
                          field_name=f"{where}.webhook.once_per")
        if spec.signature_secret and not self.project.get_env(spec.signature_secret):
            self._add("warning", f"Trigger '{trigger.id}': the signature secret {spec.signature_secret} is not "
                      "set in the project's .env.", field_name=f"{where}.webhook.signature_secret")
        self._check_input_names(trigger, where)
        if spec.example is None:
            return
        scope = trigger_webhook.context(spec.example, str(spec.example), {}, {})
        try:
            inputs = trigger_webhook.run_inputs(trigger, scope)
            if self.flow.inputs:
                validate_form_values(self.flow.inputs, inputs, use_defaults=True)
        except ValueError as err:
            self._add("error", f"Trigger '{trigger.id}' with its example: {err}", field_name=f"{where}.inputs")

    def _check_after(self, trigger: Any, where: str) -> None:
        """The other flow exists and is another one; input names (their
        values come from the run, checked when it fires)."""
        if trigger.after != "*":
            # The flow's id (a renamed file may differ; the run guard catches that case)
            if trigger.after == self.flow.id:
                self._add("error", f"Trigger '{trigger.id}': a flow cannot start after itself.",
                          field_name=f"{where}.after")
            else:
                try:
                    FlowLoaderService().find_flow_file(self.project_dir, trigger.after)
                except Exception:
                    self._add("error", f"Trigger '{trigger.id}': there is no flow '{trigger.after}' "
                              "(its file name in flows/ without .md).", field_name=f"{where}.after")
        self._check_input_names(trigger, where)

    def _check_input_names(self, trigger: Any, where: str) -> None:
        if not self.flow.inputs:
            return
        unknown = sorted(set(trigger.inputs) - self.declared)
        if unknown:
            self._add("error", f"Trigger '{trigger.id}': inputs: unknown field(s) {', '.join(unknown)}; "
                      f"declared: {', '.join(sorted(self.declared))}.", field_name=f"{where}.inputs")
        missing = [f.name for f in self.flow.inputs
                   if f.required and f.default is None and f.name not in trigger.inputs]
        if missing:
            example = TEMPLATE_EXAMPLE.get(trigger.kind, "{{ data.x }}")
            self._add("error", f"Trigger '{trigger.id}': inputs: '{missing[0]}' is required; give it a value "
                      f"or a template like '{example}'.", field_name=f"{where}.inputs")

    def _add(self, severity: str, message: str, step: FlowStep | None = None,
             path: tuple[int | str, ...] = (), field_name: str | None = None) -> None:
        self.problems.append(FlowProblem(
            severity=severity, message=message, step_id=step.id if step else None,
            step_path=list(path), field=field_name,
        ))

    # --- steps ---------------------------------------------------------------

    def _check_steps(self, steps: list[FlowStep], prefix: tuple[int | str, ...], scope: _Scope) -> None:
        visible = dict(scope.earlier_steps)
        for index, step in enumerate(steps):
            path = prefix + (index,)
            step_scope = _Scope(earlier_steps=dict(visible), loop_vars=set(scope.loop_vars),
                                item_fields=dict(scope.item_fields), item_var=scope.item_var)

            for key, value in (step.inputs or {}).items():
                self._check_value(value, step, path, f"inputs.{key}", step_scope)

            if step.type.value == "agent":
                self._check_agent(step, path)
            elif step.type.value == "script":
                self._check_script(step, path)
            elif step.type.value == "tool":
                self._check_tool(step, path, step_scope)
            elif step.type.value == "flow":
                self._check_sub_flow(step, path, set((step.inputs or {}).keys()))
            elif step.type.value == "loop":
                target = step.loop_over if step.loop_over is not None else (step.over or step.items)
                self._check_value(target, step, path, "over", step_scope)
                if not step.steps and step.flow_ref:
                    passed = {step.item_var or "item"} | (set(step.inputs or {}) - {"items", "over", "loop_over"})
                    self._check_sub_flow(step, path, passed)
                if step.steps:
                    inner = _Scope(
                        earlier_steps=dict(visible),
                        loop_vars=set(scope.loop_vars) | {step.item_var or "item", "loop"},
                        item_fields=dict(scope.item_fields),
                        item_var=step.item_var or "item",
                    )
                    items = self._items_shape(target, visible)
                    inner.item_fields.pop(step.item_var or "item", None)
                    if items is not None:
                        inner.item_fields[step.item_var or "item"] = (items, target)
                    # Loop inputs are part of every iteration's variables
                    inner.loop_vars |= set((step.inputs or {}).keys())
                    self._check_steps(step.steps, path, inner)
            elif step.type.value == "condition":
                own = _Scope(step_scope.earlier_steps, step_scope.loop_vars | set(step.inputs or {}), step_scope.item_fields,
                         step_scope.item_var)
                self._check_value(_as_expression(step.condition), step, path, "condition", own)
                # Branch steps: [i, "then", j] / [i, "else", j]
                for marker, branch in (("then", step.then_steps), ("else", step.else_steps)):
                    if branch:
                        inner = _Scope(earlier_steps=dict(visible), loop_vars=set(own.loop_vars),
                                       item_fields=dict(own.item_fields), item_var=own.item_var)
                        self._check_steps(branch, path + (marker,), inner)
            elif step.type.value == "decision":
                own = _Scope(step_scope.earlier_steps, step_scope.loop_vars | set(step.inputs or {}), step_scope.item_fields,
                         step_scope.item_var)
                self._check_value(step.state, step, path, "state", own)
                for name, question in (step.questions or {}).items():
                    self._check_value(question.instructions, step, path, f"questions.{name}.instructions", own)
            elif step.type.value == "hitl":
                own = _Scope(step_scope.earlier_steps, step_scope.loop_vars | set(step.inputs or {}), step_scope.item_fields,
                         step_scope.item_var)
                self._check_value(step.message, step, path, "message", own)
                self._check_value(step.show, step, path, "show", own)
                for form_field in step.form or []:
                    if not _IDENTIFIER.match(form_field.name):
                        self._add("error", f"Form field '{form_field.name}': a name is letters, digits and _ "
                                  f"(later steps read it as {{{{ steps.{step.id}.<name> }}}}). Name it "
                                  f"'{_identifier(form_field.name)}' and put the words in its label: "
                                  f"`label: \"{form_field.name}\"`.", step, path, f"form.{form_field.name}")
                    self._check_value(
                        form_field.default, step, path, f"form.{form_field.name}", own
                    )

            visible[step.id] = step

    def _check_agent(self, step: FlowStep, path: tuple[int | str, ...]) -> None:
        if step.agent_id in self.new_agents:
            pass  # the draft brings it; its file was checked on its own
        else:
            self._check_agent_file(step, path)
        self._check_agent_task(step, path)

    def _check_agent_file(self, step: FlowStep, path: tuple[int | str, ...]) -> None:
        try:
            _, agent_file = agent_loader.agent_file(self.project, step.agent_id or "vaf_default")
        except Exception:
            known = agent_loader.agent_ids(self.project.agents_dir)
            self._add("error", f"Agent '{step.agent_id}' not found in agents/."
                      f"{self._drafted_hint('agent', step.agent_id) or _hint(step.agent_id, known)}"
                      # gpt-oss read "Did you mean" three rounds long as a guess
                      # and never wrote the agent it named
                      f"{'' if self.drafted['agent'] else ' A new agent: write it as an agent file of its own.'}",
                      step, path, "agent_id")
        else:
            self._check_cloud_model(step, path, agent_file)

    def _check_agent_task(self, step: FlowStep, path: tuple[int | str, ...]) -> None:
        task = self._task(step.task_id)
        if task is None:
            if step.task_id and step.task_id not in self.new_tasks:
                known = [t.task_id for t in task_loader.list_tasks(self.project.tasks_dir)]
                hint = self._drafted_hint("task", step.task_id) or \
                    f"{_hint(step.task_id, known)} A new task: write it as a task file of its own."
                self._add("error", f"Task '{step.task_id}' not found in tasks/.{hint}", step, path, "task_id")
            return

        mapped = set((step.inputs or {}).keys())
        needed = list(task.input_variables)
        in_prompt = set(_template_variables(task.prompt_template))
        for name in task.input_variables:
            if name not in in_prompt:
                # Declared and passed, but the prompt never shows it: the
                # model judges without it (a builder wrote "You receive a
                # source text" with no {{ text }} anywhere)
                self._add(
                    "error",
                    f"Task '{step.task_id}' declares input '{name}' but its prompt does not use it: the model "
                    f"never sees it. Put '{{{{ {name} }}}}' into the task's prompt where it belongs (the text "
                    "to work on on a line of its own), or remove it from input_variables.",
                    step, path, "task_id",
                )
        for name in in_prompt:
            if name not in needed:
                needed.append(name)
        for name in needed:
            if name not in mapped:
                self._add(
                    "error",
                    f"Task '{step.task_id}' needs input '{name}', but it is not mapped.",
                    step, path, f"inputs.{name}",
                )
        used = set(needed)
        for name in mapped - used:
            self._add(
                "warning",
                f"Input '{name}' is not used by task '{step.task_id}'.",
                step, path, f"inputs.{name}",
            )

    def _drafted_hint(self, kind: str, wanted: str | None) -> str:
        """For a name the draft's own files do not have: their names say
        what they are saved as, and the two ways to make them match."""
        names = self.drafted[kind]
        if not names:
            return ""
        field_name = "task_id" if kind == "task" else "agent_id"
        saved = ", ".join(f"'{name}' (saved as '{definition_slug(name)}')" for name in names)
        return (f" The draft's {kind} file is named {saved}: a {kind}'s name is its id. Give the {kind} file "
                f"`name: {wanted}`, or this step `{field_name}: {definition_slug(names[0])}`.")

    def _check_sub_flow(self, step: FlowStep, path: tuple[int | str, ...], passed: set[str]) -> None:
        flow_id = step.flow_ref or ""
        if flow_id == self.flow.id:
            self._add("error", f"Flow '{flow_id}' cannot run itself.", step, path, "flow_ref")
            return
        try:
            sub_flow = FlowLoaderService().load_flow_by_id(flow_id, self.project_dir)
        except Exception as exc:
            self._add("error", f"Flow '{flow_id}' not found or not loadable: {exc}", step, path, "flow_ref")
            return
        if not sub_flow.inputs:
            return  # undeclared inputs: anything is accepted
        declared = {f.name: f for f in sub_flow.inputs}
        for name, form_field in declared.items():
            if form_field.required and form_field.default is None and name not in passed:
                self._add("error", f"Flow '{flow_id}' needs input '{name}', but it is not mapped.",
                          step, path, f"inputs.{name}")
        for name in sorted(passed - set(declared)):
            self._add("error", f"Flow '{flow_id}' has no input '{name}' (inputs: {', '.join(sorted(declared))}).",
                      step, path, f"inputs.{name}")

    def _check_cloud_model(self, step: FlowStep, path: tuple[int | str, ...], agent_file: Path) -> None:
        try:
            model = agent_loader.load_from_file(agent_file).model
        except Exception:
            return  # a broken agent file is reported when the step runs
        if is_cloud_model(model) and not cloud_allowed(self.project.get_env(CLOUD_SETTING)):
            self._add(
                "error",
                f"Agent '{step.agent_id}' uses the cloud model '{model}', but cloud models are "
                f"disabled for this project ({CLOUD_SETTING}=true in the project's .env allows them).",
                step, path, "agent_id",
            )

    def _check_script(self, step: FlowStep, path: tuple[int | str, ...]) -> None:
        source = step.script or ""
        if "\n" in source.strip() or re.match(r"\s*(def|import|from)\s", source):
            # Code written into the YAML would run as a shell command
            name = re.search(r"\bdef\s+(\w+)", source)
            function = name.group(1) if name else "my_function"
            self._add("error", "The code of a script step goes into a ```python block in the flow file's body "
                      f"(below the frontmatter), and 'script' names its function: `script: {function}`.",
                      step, path, "script")
            return
        code = None if step.execution_mode == "cli" else self.flow.inline_scripts.get(step.script or "")
        if code is None:
            # python mode runs no command: without a function the run fails there
            if step.execution_mode == "python" and not self._disk_script(source):
                self._add("error", f"There is no Python function '{source}': no ```python block of the flow "
                          f"defines it (a block needs its closing ```), and there is no "
                          f"{settings.SCRIPTS_DIRNAME}/{source}.py.", step, path, "script")
            elif step.execution_mode != "python" and not script_runner.command_found(
                    source, self.project_dir, self.project.env_file_values()):
                # A name without a function is run as a command: granite4.2
                # named "built-in script helpers" that do not exist, and the
                # trial only gave the command a sample
                program = (source.split() or [""])[0]
                self._add("error", f"Script '{source}' runs nothing: no ```python block of the flow defines a "
                          f"function '{source}', there is no file {settings.SCRIPTS_DIRNAME}/{source}, and no "
                          f"program '{program}' on the PATH. VAF has no built-in scripts: write the function "
                          f"in a ```python block below the frontmatter (and execution_mode: python).",
                          step, path, "script")
            return  # disk script or CLI command: not analysed
        function = _find_function(code, step.script or "")
        if function is None:
            self._add("error", f"Inline function '{step.script}' is not defined.", step, path, "script")
            return
        if code not in self._escapes_checked:
            # once per code block, at the first step that runs it
            self._escapes_checked.add(code)
            for message in script_escapes.problems(code):
                self._add("error", f"Script '{step.script}', {message}", step, path, "script")
        params, required, accepts_any = function
        mapped = set((step.inputs or {}).keys())
        for name in required:
            if name not in mapped:
                self._add(
                    "error",
                    f"Function '{step.script}' requires argument '{name}', but it is not mapped.",
                    step, path, f"inputs.{name}",
                )
        if not accepts_any:
            for name in sorted(mapped - set(params)):
                self._add(
                    "error",
                    f"Function '{step.script}' has no parameter '{name}' "
                    f"(parameters: {', '.join(params) or '-'}).",
                    step, path, f"inputs.{name}",
                )

    def _disk_script(self, name: str) -> bool:
        scripts = Path(self.project.path) / settings.SCRIPTS_DIRNAME
        candidate = scripts / name
        return candidate.is_file() or candidate.with_suffix(".py").is_file()

    def _check_tool(self, step: FlowStep, path: tuple[int | str, ...], scope: _Scope) -> None:
        """The tool exists and is one for flows (its flow_note otherwise, as
        a warning when it runs but rarely helps), its required arguments are
        mapped, no unknown ones; a tool that needs approval has 'approve: true'
        and a review step before it (approve: true alone runs it unasked)."""
        from visual_agent_forge.backend.forge.tools import get_all_tools_map

        tool = get_all_tools_map().get(step.tool or "")
        if tool is None:
            flow_tools = [n for n, t in get_all_tools_map().items() if getattr(t, "in_flows", True)]
            self._add("error", f"There is no tool '{step.tool}'.{_hint(step.tool, flow_tools, show_all=False)} "
                      "The tools are in docs/reference/tools.md.", step, path, "tool")
            return
        note = getattr(tool, "flow_note", None)
        if not getattr(tool, "in_flows", True):
            self._add("error", f"Tool '{step.tool}' is not for flows" + (f": {note}" if note else "."),
                      step, path, "tool")
            return
        if note:
            self._add("warning", f"Tool '{step.tool}': {note}", step, path, "tool")
        args_model = getattr(tool, "args_model", None)
        if args_model is not None:
            fields = {n: f for n, f in args_model.model_fields.items() if not n.startswith("_")}
            mapped = set((step.inputs or {}).keys())
            for name, info in fields.items():
                if info.is_required() and name not in mapped:
                    self._add("error", f"Tool '{step.tool}' requires argument '{name}', but it is not mapped.",
                              step, path, f"inputs.{name}")
            for name, info in fields.items():
                value = (step.inputs or {}).get(name)
                # An argument that selects numbers ('rows: 0-20') read as a count:
                # 'rows: 100' meant as "up to 100 rows" selects row 100 alone
                if "not a count" in (info.description or "") and _plain_number(value):
                    self._add("error", f"'{name}: {value}' on tool '{step.tool}' selects number {value} alone: "
                              f"{info.description}. Leave '{name}' out, or write a range such as '0-99'.",
                              step, path, f"inputs.{name}")
            for name, info in fields.items():
                if name in mapped and (why := self._text_for_list(info.annotation, step.inputs[name])):
                    self._add("error", f"'{name}' on tool '{step.tool}' takes a list, {why}: "
                              f"{_as_list_hint(name, step.inputs[name])}", step, path, f"inputs.{name}")
            for name in sorted(mapped - set(fields)):
                self._add("error", f"Tool '{step.tool}' has no argument '{name}' "
                          f"(arguments: {', '.join(fields) or '-'}).{_hint(name, list(fields), show_all=False)}",
                          step, path, f"inputs.{name}")
        flag = getattr(tool, "requires_approval", False)
        if flag and not step.approve:
            needs = _approval_needed(flag, step.inputs or {})
            if needs is False:
                return
            note = getattr(tool, "approval_note", "")
            self._add(
                "error" if needs else "warning",
                f"Tool '{step.tool}' needs a person's approval{'' if needs else f' ({note})' if note else ' for some calls'}: "
                "set 'approve: true' on the step and put a review step before it.",
                step, path, "approve",
            )
        elif flag and _approval_needed(flag, step.inputs or {}) is not False and \
                not any(s.type.value == "hitl" for s in scope.earlier_steps.values()) and \
                not _fixed_in_file(tool, step.inputs or {}):
            self._add(
                "error",
                f"Tool '{step.tool}' runs without asking ('approve: true') and no review step comes before it: "
                "nobody sees what it will do. Put a 'hitl' step before it (or before the loop it is in) that "
                "shows what will happen." + _fixed_hint(tool),
                step, path, "approve",
            )

    def _text_for_list(self, annotation: Any, value: Any) -> str | None:
        """Why a list argument gets one text (the tool refuses it when the
        step runs), or None: fixed text, text around a template, or a flow
        input that is not a list. A step's result is left to the run, its
        type is often only known then."""
        if not _takes_list(annotation) or not isinstance(value, str):
            return None
        if "{" not in value:
            return "but gets the text " + json.dumps(value, ensure_ascii=False)
        whole = _WHOLE_INPUT.match(value)
        if whole:
            declared = next((f for f in self.flow.inputs if f.name == whole.group(1)), None)
            if declared is not None and declared.type.value != "list":
                return f"but flow input '{declared.name}' is {declared.type.value}, one value"
            return None
        if not _WHOLE_EXPRESSION.match(value):
            return "but text with a template in it is one text"
        return None

    # --- references ------------------------------------------------------------

    def _check_loop_helper(self, value: str, scope: _Scope, step: FlowStep | None, path: tuple,
                           field_name: str) -> None:
        """`loop.item` and the like: other flow tools name the current item
        so, VAF names it by the loop's item_var; `loop` holds only counters.
        Inside a Jinja for loop of the value Jinja's own `loop` applies."""
        if scope.item_var is None or "{%" in value:
            return
        for attr in dict.fromkeys(re.findall(r"(?<![\w.])loop\.(\w+)", value)):
            if attr in LOOP_HELPER_FIELDS:
                continue
            if attr in ITEM_GUESSES:
                fix = f"the current item is '{{{{ {scope.item_var} }}}}' (the loop's item_var)"
            else:
                fix = f"for the current item use '{{{{ {scope.item_var} }}}}' (the loop's item_var)"
            self._add("error", f"'loop.{attr}' does not exist: {fix}; 'loop' only counts: "
                      f"{', '.join(f'loop.{name}' for name in LOOP_HELPER_FIELDS)}.", step, path, field_name)

    def _check_value(self, value: Any, step: FlowStep, path: tuple[int | str, ...],
                     field_name: str, scope: _Scope) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                self._check_value(item, step, path, f"{field_name}.{key}", scope)
            return
        if isinstance(value, list):
            for item in value:
                self._check_value(item, step, path, field_name, scope)
            return
        if not isinstance(value, str) or "{" not in value:
            return

        try:
            names = meta.find_undeclared_variables(_ENV.parse(value))
        except TemplateSyntaxError as exc:
            self._add("error", f"Template error: {exc.message}", step, path, field_name)
            return

        for step_id, attr in _STEPS_REF.findall(value):
            target = scope.earlier_steps.get(step_id)
            if target is None:
                here = sorted(scope.earlier_steps)
                self._add(
                    "error",
                    f"'steps.{step_id}' is not available here (unknown, later, or "
                    f"inside another loop).{_hint(step_id, here, what='Steps before this one')}",
                    step, path, field_name,
                )
            elif attr:
                shape = self._shape(target)
                if shape == result_shapes.TEXT_SHAPE:
                    source = f"tool '{target.tool}'" if target.type.value == "tool" else f"script '{target.script}'"
                    self._add("error", f"'steps.{step_id}.{attr}': {source} gives text, without "
                              f"fields; use '{{{{ steps.{step_id} }}}}' itself.", step, path, field_name)
                elif shape == result_shapes.LIST_SHAPE:
                    # A loop's results, a script's list: no fields, the run fails there
                    what = "a list, one result per item" if target.type.value == "loop" else \
                        f"what function '{target.script}' returns: a list"
                    self._add("error", f"'steps.{step_id}.{attr}': the result of step '{step_id}' is {what}, "
                              f"without fields; use '{{{{ steps.{step_id} }}}}' itself.", step, path, field_name)
                elif result_shapes.unknown_field(shape, attr) and attr not in _DICT_METHODS:
                    # A result fixed by code (a tool's, a script's): a wrong field fails the run
                    is_tool = target.type.value in ("tool", "script")
                    source = (f"result of tool '{target.tool}'" if target.type.value == "tool" else
                              f"dict function '{target.script}' returns") if is_tool else \
                        f"{_RESULT_OF.get(target.type.value, 'output_schema')}"
                    known = result_shapes.field_names(shape)
                    self._add(
                        "error" if is_tool else "warning",
                        f"'{attr}' is not in the {source} of step '{step_id}' "
                        f"(fields: {', '.join(sorted(known)) or '-'}).{_hint(attr, known, show_all=False)}"
                        f"{result_shapes.only_with(shape, attr)}",
                        step, path, field_name,
                    )

        self._check_loop_helper(value, scope, step, path, field_name)

        # Item fields: of a loop's item_var, and of a Jinja for loop in this
        # value ({% for row in steps.evaluate_loop %} ... {{ row.title }})
        item_fields = dict(scope.item_fields)
        for var, target in _JINJA_FOR.findall(value):
            items = self._items_shape("{{ " + target + " }}", scope.earlier_steps)
            if items is not None:
                item_fields[var] = (items, target)
        for var, (items, over) in item_fields.items():
            for attr in re.findall(rf"(?<![\w.]){re.escape(var)}\.(\w+)", value):
                if result_shapes.unknown_field(items, attr) and attr not in _DICT_METHODS:
                    known = result_shapes.field_names(items)
                    self._add(
                        "error",
                        f"'{var}.{attr}': the items of {over.strip()} have no field '{attr}' "
                        f"(fields: {result_shapes.fields_text(items)}).{_hint(attr, known, show_all=False)}"
                        f"{result_shapes.only_with(items, attr)}",
                        step, path, field_name,
                    )

        for name in _INPUTS_REF.findall(value):
            self._used_inputs.add(name)
            if self.declared and name not in self.declared:
                self._add(
                    "error",
                    f"Flow input '{name}' is not declared (add it to the flow's inputs: "
                    f"{', '.join(sorted(self.declared))}).",
                    step, path, field_name,
                )
            elif self.inputs is not None and name not in self.inputs:
                self._add("error", f"Flow input '{name}' is not provided.", step, path, field_name)

        for name in names:
            if name in _BUILTIN_NAMES or name in scope.loop_vars:
                continue
            if self.inputs is not None and name in self.inputs:
                continue
            if name in _PYTHON_FUNCTIONS and re.search(rf"\b{name}\s*\(", value):
                # Python in a template (len(x)): fails at run time, whatever the inputs
                self._add("error", f"'{name}(...)' is Python; templates and conditions are Jinja: use "
                          f"{_PYTHON_FUNCTIONS[name]}.", step, path, field_name)
                continue
            severity = "error" if self.inputs is not None else "warning"
            self._add(
                severity,
                f"Unknown variable '{name}' (not a loop variable; use "
                f"'inputs.{name}' for a flow input).",
                step, path, field_name,
            )

    # --- lookups -----------------------------------------------------------------

    def _task(self, task_id: str | None) -> TaskConfig | None:
        if not task_id:
            return None
        if task_id not in self._tasks:
            try:
                self._tasks[task_id] = task_loader.load_from_file(
                    task_loader.task_file(self.project.tasks_dir, task_id)
                )
            except Exception:
                self._tasks[task_id] = None
        return self._tasks[task_id]

    def _shape(self, step: FlowStep) -> result_shapes.Shape | None:
        """The fields of a step's structured result, if known: an agent
        task's object output_schema, a tool's data (its data_note), a HITL
        form, a decision's questions."""
        from visual_agent_forge.backend.forge.tools import get_all_tools_map

        if step.type.value == "hitl":
            return {f.name: None for f in step.form or []}
        if step.type.value == "decision":
            return {name: None for name in step.questions or {}}
        if step.type.value == "tool":
            return result_shapes.tool_shape(get_all_tools_map().get(step.tool or ""), step.inputs or {})
        if step.type.value == "loop":
            return result_shapes.LIST_SHAPE
        if step.type.value == "script":
            code = self.flow.inline_scripts.get(step.script or "")
            return result_shapes.script_shape(code, step.script or "") if code else None
        if step.type.value != "agent":
            return None
        task = self._task(step.task_id)
        return result_shapes.schema_shape(task.output_schema if task else None)

    def _items_shape(self, target: Any, visible: dict[str, FlowStep]) -> result_shapes.Shape | None:
        """The record shape of what a loop goes over, when it is a list field
        of an earlier result (`{{ steps.mails.emails }}`), or an earlier
        loop's results (`{{ steps.rate }}`: each item is what its last step
        gives, the task's answer itself, not keyed by the step)."""
        whole = _STEP_REF.match(target) if isinstance(target, str) else None
        loop = visible.get(whole.group(1)) if whole else None
        if loop is not None and loop.type.value == "loop" and loop.steps:
            items = self._shape(loop.steps[-1])
            return items if isinstance(items, dict) and items != result_shapes.LIST_SHAPE else None
        found = _LIST_REF.match(target) if isinstance(target, str) else None
        step = visible.get(found.group(1)) if found else None
        shape = self._shape(step) if step else None
        items = shape.get(found.group(2)) if shape else None
        return items if isinstance(items, dict) else None


_DICT_METHODS = {"items", "keys", "values", "get"}
# Python functions models write into Jinja, with what Jinja has instead
_PYTHON_FUNCTIONS = {
    "len": "'x | length'", "str": "'x | string'", "int": "'x | int'", "float": "'x | float'",
    "list": "'x | list'", "sorted": "'x | sort'", "sum": "'x | sum'", "min": "'x | min'", "max": "'x | max'",
    "round": "'x | round'", "abs": "'x | abs'", "bool": "'x' itself (empty is false)",
    "any": "'x | select | list | length > 0'", "all": "'x | reject | list | length == 0'",
}
_LIST_REF = re.compile(r"^\s*\{\{\s*steps\.(\w+)\.(\w+)\s*\}\}\s*$")
_STEP_REF = re.compile(r"^\s*\{\{\s*steps\.(\w+)\s*\}\}\s*$")
# {% for row in steps.x %} or {% for row in steps.x.rows if ... %}
_JINJA_FOR = re.compile(r"\{%-?\s*for\s+(\w+)\s+in\s+(steps\.\w+(?:\.\w+)?)")
# Where a step's result fields come from, for the warning about an unknown one
_RESULT_OF = {"hitl": "form", "decision": "questions"}


MAX_LISTED = 12


def _plain_number(value: Any) -> bool:
    """A literal number (100 or '100'), not a range or a reference."""
    return (isinstance(value, int) and not isinstance(value, bool)) or (
        isinstance(value, str) and value.strip().isdigit())


_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_identifier = input_name


_WHOLE_EXPRESSION = re.compile(r"^\s*\{\{[^{}]*\}\}\s*$")
_WHOLE_INPUT = re.compile(r"^\s*\{\{\s*inputs\.(\w+)\s*\}\}\s*$")


def _has_review(steps: list[FlowStep]) -> bool:
    """A hitl step anywhere, also in branches and loops."""
    for step in steps:
        if step.type.value == "hitl":
            return True
        nested = [getattr(step, name, None) for name in ("steps", "then_steps", "else_steps")]
        if any(isinstance(part, list) and _has_review(part) for part in nested):
            return True
    return False


def _fixed_in_file(tool: Any, inputs: dict[str, Any]) -> bool:
    """The arguments that decide where the call goes (safe_when_fixed) are
    plain values of the flow file or left out: no template, so no model and
    no input set from outside (a trigger's mail, start_flow) chooses them."""
    names = getattr(tool, "safe_when_fixed", ())
    return bool(names) and not any(_is_template(inputs.get(name)) for name in names)


def _fixed_hint(tool: Any) -> str:
    names = getattr(tool, "safe_when_fixed", ())
    if not names:
        return ""
    return (f" Or write {' and '.join(f'`{n}`' for n in names)} as fixed values (e.g. "
            f"{names[0]}: [\"you@example.com\"]): then it reaches only them, and no review is needed.")


def _as_list_hint(name: str, text: str) -> str:
    """How to write it: a list in quotes ("['a@b.de']") loses the quotes,
    one value gets brackets."""
    try:
        parsed = yaml.safe_load(text.strip()) if text.strip().startswith("[") else None
    except yaml.YAMLError:
        parsed = None
    if isinstance(parsed, list):
        return (f"a list in quotes is text; write it without them: {name}: "
                f"{json.dumps(parsed, ensure_ascii=False)}.")
    return f"write it in brackets, e.g. {name}: [{json.dumps(text, ensure_ascii=False)}]."


def _takes_list(annotation: Any) -> bool:
    """list[...] or list[...] | None, without a text alternative."""
    if typing.get_origin(annotation) is list or annotation is list:
        return True
    if typing.get_origin(annotation) in (typing.Union, types.UnionType):
        options = [a for a in typing.get_args(annotation) if a is not type(None)]
        return bool(options) and all(typing.get_origin(a) is list or a is list for a in options)
    return False


def _hint(name: str | None, known: list[str], show_all: bool = True, what: str = "Known") -> str:
    """' Did you mean 'x'?' for a close name, else the known names (up to
    MAX_LISTED) when `show_all`."""
    close = difflib.get_close_matches(name or "", known, n=2, cutoff=0.6)
    if close:
        return " Did you mean " + " or ".join(f"'{c}'" for c in close) + "?"
    if not show_all:
        return ""
    if not known:
        return f" {what}: none."
    more = f" (+{len(known) - MAX_LISTED} more)" if len(known) > MAX_LISTED else ""
    return f" {what}: {', '.join(known[:MAX_LISTED])}{more}."


def _as_expression(value: str | None) -> str | None:
    """Conditions may be written with or without {{ }}."""
    if value is None or "{{" in value:
        return value
    return "{{ " + value + " }}"


def _template_variables(template: str) -> list[str]:
    try:
        return sorted(meta.find_undeclared_variables(_ENV.parse(template or "")))
    except TemplateSyntaxError:
        return []


def _find_function(code: str, name: str) -> tuple[list[str], list[str], bool] | None:
    """(all parameter names, required ones, accepts **kwargs) of a top-level
    function in the given code."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return None
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            args = node.args
            positional = args.posonlyargs + args.args
            defaults_from = len(positional) - len(args.defaults)
            params = [a.arg for a in positional] + [a.arg for a in args.kwonlyargs]
            required = [a.arg for i, a in enumerate(positional) if i < defaults_from]
            required += [a.arg for a, d in zip(args.kwonlyargs, args.kw_defaults) if d is None]
            return params, required, args.kwarg is not None
    return None


def check_flow(
    flow: FlowConfig, project: ProjectContext, inputs: dict[str, Any] | None = None,
    new_tasks: set[str] | None = None,
) -> list[FlowProblem]:
    return FlowChecker(flow, project, inputs, new_tasks).run()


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
    if not text.lstrip().startswith("---") and "```" in text:
        # No code block was a flow (draft_parts took the whole answer): the
        # YAML error about the answer's first line would say nothing useful
        blocks = _code_blocks_closed(text)
        if blocks and not blocks[-1][1]:
            # qwen3.8 wrote 14k tokens of a changed flow into a full 32k
            # context: the flow block broke off before its frontmatter ended
            return [FlowProblem(severity="error", field="answer", message=(
                "The answer ends inside a code block: it was cut off, most likely because the context (num_ctx) "
                "was full. Write the whole flow file again, shorter: no explanations around it, short comments, "
                "and keep every part the request does not change as it is. (Or give the agent a larger num_ctx.)"))]
        return [FlowProblem(severity="error", field="answer", message=(
            "The answer has no flow file: none of its code blocks starts with a frontmatter that holds "
            "'steps:' ('---', name, inputs, steps, '---'). Write the flow in one ````markdown block like that, "
            "the ```python blocks after the closing '---'."))]
    problems: list[FlowProblem] = []
    new_agents: set[str] = set()
    for agent_text in agent_files or []:
        name = _name_in(agent_text)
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
        name = _name_in(task_text)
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
    try:
        config = loader.load_flow_from_text(text, flow_id or "flow")
    except ValidationError as exc:
        whole = False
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
            config = loader.load_flow_from_text(text, flow_id or "flow", leave_out=leave_out)
        except Exception:
            return problems
        problems = [_on_error_hint(p, config) for p in problems]
    except Exception as exc:
        return problems + [FlowProblem(severity="error", message=str(exc))]
    checker = FlowChecker(config, project, None, new_tasks, new_agents)
    checker._tasks.update(drafted)
    checker.drafted = {"task": list(dict.fromkeys(t.name for t in drafted.values())),
                       "agent": [n for n in dict.fromkeys(_name_in(a) for a in agent_files or []) if n]}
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
    return [body for body, _ in _code_blocks_closed(answer)]


def _code_blocks_closed(answer: str) -> list[tuple[str, bool]]:
    """The contents of an answer's code blocks. A block closes at a line
    with just its own fence (a flow in four backticks keeps its ```python
    blocks inside); one the model did not close runs to the end, as the
    chat reads it. Models also close a block at the end of a text line
    (`</code>````), or open the next file without closing: a line ending in
    the fence closes, and the same fence opening a markdown or yaml block
    ends the one before. A flow in three backticks with a ```python block
    inside: the inner block opens and closes within it (its closing fence
    is not the flow's end). With each block whether it ended before the
    answer did: one that runs to the end may be an answer cut off at the
    context limit."""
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
        blocks.append(("\n".join(body).strip(), closed))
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
            f"Put the value of {keys} in the file '{_name_in(body) or '?'}' in quotes (it contains ': ', which "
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
                                    f"not have.{_hint(tool, known, show_all=False)}")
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


def replaced_files(project: ProjectContext, task_files: list[str], agent_files: list[str],
                   flow_text: str = "") -> list[FlowProblem]:
    """Files of a draft named like files the project has. Used by this flow
    only: they replace them when the draft is taken over (a warning, so the
    person sees it; git keeps the old one). Used by another flow too: an
    error, the change goes into a copy of its own (name_v2); merging the
    two is the person's call after comparing, not a model's. Built into VAF:
    not a flow's to change."""
    own = _own_flow_ids(project, flow_text)
    problems = []
    for kind, texts, builtin, find in (
            ("task", task_files, task_loader.is_builtin,
             lambda name: task_loader.task_file(project.tasks_dir, name)),
            ("agent", agent_files, agent_loader.is_builtin,
             lambda name: agent_loader.agent_file(project, name)[1])):
        for text in texts:
            name = _name_in(text)
            names = [n for n in dict.fromkeys([name, definition_slug(name or "")]) if n]
            if any(builtin(n) for n in names):
                problems.append(FlowProblem(
                    severity="error", field=f"{kind} file",
                    message=f"'{name}' is {'an' if kind == 'agent' else 'a'} {kind} built into VAF: a flow does not "
                            f"change it. Use it as it is (leave its file out), or give the new {kind} another name."))
                continue
            path = next((p for p in (_found(lambda n=n: find(n)) for n in names) if p is not None), None)
            if path is None:
                continue
            where = path.relative_to(Path(project.path)).as_posix() if path.is_relative_to(Path(project.path)) else path.name
            others = [flow for flow in users_of(project, kind, path.stem) if flow not in own]
            if others:
                copy = next_version(path.stem, lambda n: _found(lambda: find(n)) is not None)
                problems.append(FlowProblem(
                    severity="error", field=f"{kind} file",
                    message=f"{where} is also used by flow {', '.join(repr(f) for f in others)}: changing it would "
                            f"change that flow too. Give the changed {kind} a name of its own, '{copy}' (its file's "
                            f"name: {copy}), and use that in this flow; the person merges them later if they want."))
            else:
                problems.append(FlowProblem(
                    severity="warning", field=f"{kind} file",
                    message=f"The draft's {kind} file replaces {where} when it is taken over (Take over all "
                            f"saves over it; git keeps the old one)."))
    return problems


def users_of(project: ProjectContext, kind: str, name: str) -> list[str]:
    """The project's flows whose steps (nested ones too) name this agent or
    task; Build a flow's own are VAF's and not counted."""
    field_name = "agent_id" if kind == "agent" else "task_id"
    found = []

    def uses(steps: list[FlowStep] | None) -> bool:
        return any(getattr(step, field_name) == name or uses(step.steps) or uses(step.then_steps)
                   or uses(step.else_steps) for step in steps or [])

    for info in FlowLoaderService().list_flow_infos(Path(project.path)):
        if not info.builtin and uses(info.config.steps):
            found.append(info.id)
    return found


def next_version(name: str, taken: Any) -> str:
    """rate_source -> rate_source_v2 (the first one free); rate_source_v2 -> _v3."""
    match = re.fullmatch(r"(.+)_v(\d+)", name)
    base, number = (match.group(1), int(match.group(2)) + 1) if match else (name, 2)
    while taken(f"{base}_v{number}"):
        number += 1
    return f"{base}_v{number}"


def _own_flow_ids(project: ProjectContext, flow_text: str) -> set[str]:
    """The flow a draft changes: the project's flow of the draft's name."""
    name = _name_in(flow_text or "")
    if not name:
        return set()
    return {info.id for info in FlowLoaderService().list_flow_infos(Path(project.path))
            if info.config.name == name or info.id == definition_slug(name)}


def _found(find: Any) -> Path | None:
    try:
        return find()
    except Exception:
        return None


def _name_in(text: str) -> str | None:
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
    return f"'{name}' is no field of a step; it would be ignored.{_hint(name, known, show_all=False)}"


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
            agent = agent_loader.load_from_text(agent_text, _name_in(agent_text) or "agent")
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
