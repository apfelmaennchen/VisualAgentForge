"""
Visual Agent Forge - Trigger check
==================================
The flow check's part for a flow's triggers: a schedule must parse, and
the inputs a trigger starts the flow with must pass the start form, since
nobody is there to correct them (a watch's and a webhook's expressions
compile, the flow a trigger follows exists, a mail trigger without a
review or a sender list is a warning).

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jinja2 import TemplateSyntaxError
from jinja2.sandbox import SandboxedEnvironment

from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.flows import trigger_schedule
from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderService
from visual_agent_forge.schemas.flows import MAIL_INPUTS, FlowConfig, FlowProblem, FlowStep
from visual_agent_forge.schemas.forms import validate_form_values

_ENV = SandboxedEnvironment()
# What a trigger's input templates can refer to, for the hint of a missing input
TEMPLATE_EXAMPLE = {"watch": "{{ data.x }}", "webhook": "{{ body.x }}", "after": "{{ run.output }}",
                    "knowledge": "{{ file.path }}"}


def has_review(steps: list[FlowStep]) -> bool:
    """A hitl step anywhere, also in branches and loops."""
    for step in steps:
        if step.type.value == "hitl":
            return True
        nested = [getattr(step, name, None) for name in ("steps", "then_steps", "else_steps")]
        if any(isinstance(part, list) and has_review(part) for part in nested):
            return True
    return False


@dataclass
class _Context:
    flow: FlowConfig
    project: ProjectContext
    problems: list[FlowProblem] = field(default_factory=list)

    @property
    def declared(self) -> set[str]:
        return {item.name for item in self.flow.inputs}

    @property
    def project_dir(self) -> Path:
        return Path(self.project.path)

    def _add(self, severity: str, message: str, field_name: str | None = None) -> None:
        self.problems.append(FlowProblem(severity=severity, message=message, field=field_name))


def problems(flow: FlowConfig, project: ProjectContext) -> list[FlowProblem]:
    context = _Context(flow, project)
    _check_triggers(context)
    return context.problems


def _check_triggers(c: _Context) -> None:
    """A schedule must parse, and the inputs a trigger starts the flow
    with must pass the start form: nobody is there to correct them."""
    for trigger in c.flow.triggers:
        where = f"triggers.{trigger.id}"
        if trigger.schedule:
            try:
                trigger_schedule.cron_trigger(trigger.schedule)
            except ValueError as err:
                c._add("error", f"Trigger '{trigger.id}': schedule {err}", field_name=f"{where}.schedule")
        if trigger.watch:
            _check_watch(c, trigger, where)
            continue
        if trigger.webhook:
            _check_webhook(c, trigger, where)
            continue
        if trigger.after:
            _check_after(c, trigger, where)
            continue
        if trigger.knowledge:
            if trigger.knowledge != "." and not (Path(c.project.knowledge_dir) / trigger.knowledge).is_dir():
                c._add("warning", f"Trigger '{trigger.id}': there is no folder '{trigger.knowledge}' in the "
                          "knowledge base (yet).", field_name=f"{where}.knowledge")
            _check_input_names(c, trigger, where)
            continue
        inputs = dict(trigger.inputs)
        if trigger.folder:
            if c.flow.inputs and trigger.input not in c.declared:
                c._add(
                    "error",
                    f"Trigger '{trigger.id}' passes the file name as input '{trigger.input}': "
                    f"declare it in the flow's inputs (or set 'input:' to one that is).",
                    field_name=f"{where}.input",
                )
                continue
            inputs[trigger.input] = "example.pdf"
        if trigger.mail:
            if not trigger.sender_list and not has_review(c.flow.steps):
                c._add(
                    "warning",
                    f"Trigger '{trigger.id}': anyone who writes to this mail folder starts the flow, and no "
                    "review step stops it: the mail decides what its agents do. `senders: you@example.com` "
                    "lets only those senders in, each proven by a DKIM signature.",
                    field_name=f"{where}.mail",
                )
            if c.flow.inputs and not c.declared & set(MAIL_INPUTS):
                c._add(
                    "error",
                    f"Trigger '{trigger.id}' hands its runs the mail, but the flow declares none of its "
                    f"inputs: declare the ones it needs ({', '.join(MAIL_INPUTS)}).",
                    field_name=f"{where}.mail",
                )
                continue
            sample = {"email_id": "42", "mail_folder": trigger.mail, "sender": "anna@example.com",
                      "to": "me@example.com", "subject": "Invoice", "date": "Mon, 21 Sep 2026",
                      "body": "Hello", "attachments": ["invoice.pdf"]}
            inputs.update({k: v for k, v in sample.items() if not c.declared or k in c.declared})
            missing = [n for n in ("IMAP_SERVER", "IMAP_USER", "IMAP_PASSWORD") if not c.project.get_env(n)]
            if missing:
                c._add("warning", f"Trigger '{trigger.id}': " + c.project.missing_env_message(
                    "IMAP", missing, "IMAP_"), field_name=f"{where}.mail")
        if c.flow.inputs:
            try:
                validate_form_values(c.flow.inputs, inputs, use_defaults=True)
            except ValueError as err:
                c._add("error", f"Trigger '{trigger.id}': inputs: {err}", field_name=f"{where}.inputs")


def _check_watch(c: _Context, trigger: Any, where: str) -> None:
    """The tool may be called unattended, the expressions parse, and the
    inputs name declared fields (their values come from the look, so
    their types are checked when it fires)."""
    from visual_agent_forge.backend.services.flows import trigger_watch

    spec = trigger.watch
    try:
        trigger_watch.check_tool(trigger)
    except ValueError as err:
        c._add("error", f"Trigger '{trigger.id}': {err}", field_name=f"{where}.watch.tool")
    for name in ("when", "items", "once_per"):
        expression = getattr(spec, name)
        if not expression:
            continue
        source = expression.strip().removeprefix("{{").removesuffix("}}")
        try:
            _ENV.compile_expression(source)
        except TemplateSyntaxError as err:
            c._add("error", f"Trigger '{trigger.id}': watch.{name}: {err}", field_name=f"{where}.watch.{name}")
    _check_input_names(c, trigger, where)


def _check_webhook(c: _Context, trigger: Any, where: str) -> None:
    """Input names; with an example body the inputs are filled from it
    and checked like the start form."""
    from visual_agent_forge.backend.services.flows import trigger_webhook

    spec = trigger.webhook
    if spec.once_per:
        try:
            _ENV.compile_expression(spec.once_per.strip().removeprefix("{{").removesuffix("}}"))
        except TemplateSyntaxError as err:
            c._add("error", f"Trigger '{trigger.id}': webhook.once_per: {err}",
                      field_name=f"{where}.webhook.once_per")
    if spec.signature_secret and not c.project.get_env(spec.signature_secret):
        c._add("warning", f"Trigger '{trigger.id}': the signature secret {spec.signature_secret} is not "
                  "set in the project's .env.", field_name=f"{where}.webhook.signature_secret")
    _check_input_names(c, trigger, where)
    if spec.example is None:
        return
    scope = trigger_webhook.context(spec.example, str(spec.example), {}, {})
    try:
        inputs = trigger_webhook.run_inputs(trigger, scope)
        if c.flow.inputs:
            validate_form_values(c.flow.inputs, inputs, use_defaults=True)
    except ValueError as err:
        c._add("error", f"Trigger '{trigger.id}' with its example: {err}", field_name=f"{where}.inputs")


def _check_after(c: _Context, trigger: Any, where: str) -> None:
    """The other flow exists and is another one; input names (their
    values come from the run, checked when it fires)."""
    if trigger.after != "*":
        # The flow's id (a renamed file may differ; the run guard catches that case)
        if trigger.after == c.flow.id:
            c._add("error", f"Trigger '{trigger.id}': a flow cannot start after itself.",
                      field_name=f"{where}.after")
        else:
            try:
                FlowLoaderService().find_flow_file(c.project_dir, trigger.after)
            except Exception:
                c._add("error", f"Trigger '{trigger.id}': there is no flow '{trigger.after}' "
                          "(its file name in flows/ without .md).", field_name=f"{where}.after")
    _check_input_names(c, trigger, where)


def _check_input_names(c: _Context, trigger: Any, where: str) -> None:
    if not c.flow.inputs:
        return
    unknown = sorted(set(trigger.inputs) - c.declared)
    if unknown:
        c._add("error", f"Trigger '{trigger.id}': inputs: unknown field(s) {', '.join(unknown)}; "
                  f"declared: {', '.join(sorted(c.declared))}.", field_name=f"{where}.inputs")
    missing = [f.name for f in c.flow.inputs
               if f.required and f.default is None and f.name not in trigger.inputs]
    if missing:
        example = TEMPLATE_EXAMPLE.get(trigger.kind, "{{ data.x }}")
        c._add("error", f"Trigger '{trigger.id}': inputs: '{missing[0]}' is required; give it a value "
                  f"or a template like '{example}'.", field_name=f"{where}.inputs")
