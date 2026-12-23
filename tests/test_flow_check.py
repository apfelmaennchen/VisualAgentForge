"""Consistency check: mapping errors are found before a flow runs."""

import asyncio
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

from flow_helpers import make_project
from visual_agent_forge.backend.api.v1.endpoints import flows as flows_endpoint
from visual_agent_forge.backend.core.project_loader import get_current_project
from visual_agent_forge.backend.services.flows.flow_check_service import check_flow
from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderService
from visual_agent_forge.backend.services.flows.flow_run_manager import FlowRunManager

TASK_SEARCH = """---
name: Search
input_variables:
  - topic
output_format: json
output_schema:
  type: object
  properties:
    summary: {type: string}
    sources: {type: array}
---
Research {{ topic }} in {{ language }}.
"""

FLOW_OK = """---
name: OK
steps:
  - id: search
    type: agent
    agent_id: a
    task_id: search
    inputs:
      topic: "{{ inputs.topic }}"
      language: "{{ inputs.language }}"
  - id: shout
    type: script
    script: shout
    inputs:
      text: "{{ steps.search.summary }}"
---

```python
def shout(text, suffix="!"):
    return text.upper() + suffix
```
"""


@pytest.fixture
def project(tmp_path):
    project = make_project(tmp_path)
    for folder in ("agents", "tasks", "flows"):
        (tmp_path / folder).mkdir()
    (tmp_path / "agents" / "a.md").write_text("---\nname: a\nmodel: m\n---\nYou help.\n")
    (tmp_path / "tasks" / "search.md").write_text(TASK_SEARCH)
    return project


def problems(project, text, inputs=None):
    flow = FlowLoaderService().load_flow_from_text(text, "f")
    return [(p.severity, p.step_id, p.field, p.message) for p in check_flow(flow, project, inputs)]


def test_valid_flow_has_no_problems(project):
    assert problems(project, FLOW_OK) == []
    assert problems(project, FLOW_OK, {"topic": "x", "language": "de"}) == []


def test_missing_task_variable_and_prompt_variable(project):
    text = FLOW_OK.replace('      language: "{{ inputs.language }}"\n', "")
    found = problems(project, text)
    assert ("error", "search", "inputs.language",
            "Task 'search' needs input 'language', but it is not mapped.") in found


def test_unused_input_is_a_warning(project):
    text = FLOW_OK.replace('      language:', '      extra: "x"\n      language:')
    assert ("warning", "search", "inputs.extra", "Input 'extra' is not used by task 'search'.") \
        in problems(project, text)


def test_script_parameters(project):
    missing = FLOW_OK.replace('      text: "{{ steps.search.summary }}"', '      other: "x"')
    found = problems(project, missing)
    assert any(p[0] == "error" and "requires argument 'text'" in p[3] for p in found)
    assert any(p[0] == "error" and "has no parameter 'other'" in p[3] for p in found)


def test_step_references_scope_and_output_schema(project):
    later = FLOW_OK.replace('"{{ inputs.topic }}"', '"{{ steps.shout }}"')
    assert any("'steps.shout' is not available here" in p[3] for p in problems(project, later))

    wrong_field = FLOW_OK.replace("steps.search.summary", "steps.search.summry")
    assert any(p[0] == "warning" and "'summry' is not in the output_schema" in p[3]
               for p in problems(project, wrong_field))


def test_loop_scope_and_flow_inputs(project):
    text = """---
name: L
steps:
  - id: topics
    type: script
    script: topics
  - id: loop
    type: loop
    over: "{{ steps.topics }}"
    item_var: company
    steps:
      - id: search
        type: agent
        agent_id: a
        task_id: search
        inputs:
          topic: "{{ company }} {{ loop.index }}"
          language: "{{ lang }}"
  - id: after
    type: script
    script: topics
    inputs:
      x: "{{ steps.search }}"
---
```python
def topics(**kwargs):
    return []
```
"""
    found = problems(project, text)
    assert any(p[1] == "after" and "'steps.search' is not available" in p[3] for p in found)
    assert ("warning", "search", "inputs.language",
            "Unknown variable 'lang' (not a loop variable; use 'inputs.lang' for a flow input).") in found
    # With run inputs: bare flow input is fine, missing ones are errors
    assert not any(p[1] == "search" and "lang" in p[3] for p in problems(project, text, {"lang": "de"}))
    assert any(p[0] == "error" and "lang" in p[3] for p in problems(project, text, {}))


def test_missing_files_and_template_syntax(project):
    text = FLOW_OK.replace("agent_id: a", "agent_id: ghost").replace(
        '"{{ inputs.topic }}"', '"{{ inputs.topic "')
    found = problems(project, text)
    assert any("Agent 'ghost' not found" in p[3] for p in found)
    assert any(p[3].startswith("Template error") for p in found)


def test_run_is_blocked_before_any_step(project, monkeypatch):
    (Path(project.path) / "flows" / "f.md").write_text(FLOW_OK)
    manager = FlowRunManager()
    monkeypatch.setattr(flows_endpoint, "manager", manager)
    app = FastAPI()
    app.include_router(flows_endpoint.router, prefix="/flows")
    app.dependency_overrides[get_current_project] = lambda: project

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            blocked = await c.post("/flows/f/run", json={"inputs": {"topic": "x"}})
            check = await c.post("/flows/check", json={"text": FLOW_OK, "inputs": {"topic": "x"}})
            runs = await c.get("/flows/executions")
            return blocked, check, runs

    blocked, check, runs = asyncio.run(scenario())
    assert blocked.status_code == 422
    detail = blocked.json()["detail"]
    assert [p["message"] for p in detail["problems"]] == ["Flow input 'language' is not provided."]
    assert runs.json() == []  # nothing was started
    assert [p["severity"] for p in check.json()["problems"]] == ["error"]


FLOW_BRANCHES = """---
name: Branches
steps:
  - id: search
    type: agent
    agent_id: a
    task_id: search
    inputs:
      topic: x
      language: de
  - id: route
    type: condition
    condition: "steps.search.sumary != ''"
    then:
      - id: review
        type: hitl
        message: "Check {{ steps.search.summary }}"
        form:
          - name: decision
            type: choice
            options: [approve, reject]
    else:
      - id: late
        type: script
        script: shout
        inputs:
          text: "{{ steps.review.decision }}"
  - id: after
    type: script
    script: shout
    inputs:
      text: "{{ steps.review }}"
---

```python
def shout(text, suffix="!"):
    return text.upper() + suffix
```
"""


def test_condition_and_hitl_references(project):
    found = problems(project, FLOW_BRANCHES)
    # condition: unknown output field is a hint
    assert any(p[1] == "route" and p[2] == "condition" and "sumary" in p[3] for p in found)
    # else branch cannot see the then branch; after the condition no branch step is visible
    assert any(p[1] == "late" and "steps.review" in p[3] for p in found)
    assert any(p[1] == "after" and "steps.review" in p[3] for p in found)
    assert not [p for p in found if p[1] == "review"]


def test_hitl_form_fields_are_output_fields(project):
    text = FLOW_BRANCHES.replace("steps.search.sumary", "steps.search.summary")
    text = text.replace('text: "{{ steps.review }}"', 'text: "{{ steps.route.decison }}"')
    flow = FlowLoaderService().load_flow_from_text(text, "f")
    # route's result is not typed (last branch result); hitl field names are
    hitl = flow.steps[1].then_steps[0]
    from visual_agent_forge.backend.services.flows.flow_check_service import FlowChecker
    assert FlowChecker(flow, project, None)._shape(hitl) == {"decision": None}


@pytest.mark.parametrize("line, expected", [
    # Build a flow put the agent's option on the step: it passed and did nothing
    ("think: false", "'think' is no field of a step: an agent's model and options"),
    ("agnet_id: x", "'agnet_id' is no field of a step; it would be ignored. Did you mean 'agent_id'?"),
])
def test_an_unknown_step_field_is_an_error(tmp_path, line, expected):
    from visual_agent_forge.backend.services.flows.flow_draft import check_text

    text = ("---\nname: F\nsteps:\n  - id: a\n    type: script\n    script: f\n    execution_mode: python\n"
            f"    {line}\n---\n```python\ndef f():\n    return 1\n```\n")
    problems = check_text(text, make_project(tmp_path), "f")
    assert [(p.severity, p.step_path, p.message[:len(expected)]) for p in problems] == [("error", [0], expected)]


REVIEWED = """---
name: Reviewed
steps:
  - id: found
    type: script
    script: found
  - id: review
    type: hitl
    message: Check the list.
    form:
      - name: keep
        type: list
        default: "{{ steps.found }}"
      - name: go
        type: buttons
        options: [ok, cancel]
  - id: add
    type: loop
    over: "{{ steps.found }}"
    steps:
      - id: one
        type: script
        script: found
        inputs:
          url: "{{ item }}"
          choice: "{{ steps.review.go }}"
  - id: done
    type: script
    script: found
---

```python
def found(url="", choice=""):
    return ["a", "b"]
```
"""


def _review_warnings(project, text):
    return [(p[2], p[3]) for p in problems(project, text) if p[1] == "review"]


def test_a_review_answer_no_step_reads_is_a_warning(project):
    """Builders wrote reviews whose answer goes nowhere (the loop takes the
    computed list, cancel runs on): the check and the trial passed them."""
    found = _review_warnings(project, REVIEWED)
    assert [f for f, _ in found] == ["form.keep", "form.go"]
    assert "no step reads its field 'keep'" in found[0][1] and "{{ steps.review.keep }}" in found[0][1]
    assert "every button runs the same steps" in found[1][1]
    assert "condition: steps.review.go == 'ok'" in found[1][1]


def test_a_read_review_answer_is_no_warning(project):
    text = REVIEWED.replace('over: "{{ steps.found }}"', 'over: "{{ steps.review.keep }}"')
    text = text.replace("  - id: done\n    type: script\n    script: found\n",
                        "  - id: done\n    type: condition\n    condition: steps.review.go == 'ok'\n"
                        "    then:\n      - id: fine\n        type: script\n        script: found\n")
    assert _review_warnings(project, text) == []
    # The whole answer passed on reads every field
    whole = REVIEWED.replace('choice: "{{ steps.review.go }}"', 'choice: "{{ steps.review }}"')
    assert _review_warnings(project, whole) == []


def test_a_script_that_empties_the_list_on_cancel_reads_the_button(project):
    """mistral-5-nano's reminders (2026-12-20): a script returns the
    customers on 'create' and none on 'cancel', and the loop of drafts
    goes over its result. The warning said every button ran the same
    steps; a false warning costs a correction round."""
    text = REVIEWED.replace(
        "  - id: add\n    type: loop\n    over: \"{{ steps.found }}\"\n",
        "  - id: select\n    type: script\n    script: found\n    inputs:\n"
        "      choice: \"{{ steps.review.go }}\"\n"
        "  - id: add\n    type: loop\n    over: \"{{ steps.select }}\"\n")
    text = text.replace('choice: "{{ steps.review.go }}"\n  - id: done', '\n  - id: done')
    assert "over: \"{{ steps.select }}\"" in text
    assert [f for f, _ in _review_warnings(project, text)] == ["form.keep"]
    # A script that reads it, but no loop goes over its result: still a warning
    alone = text.replace('over: "{{ steps.select }}"', 'over: "{{ steps.found }}"')
    assert [f for f, _ in _review_warnings(project, alone)] == ["form.keep", "form.go"]


def test_a_review_whose_result_is_carried_on_is_no_warning(project):
    """The last step's answer is the flow's result (no output), a loop's or
    a condition's: whoever reads that reads it."""
    last = REVIEWED.split("  - id: add\n")[0] + "---\n" + REVIEWED.split("---\n", 2)[2]
    assert _review_warnings(project, last) == []
    declared = last.replace("name: Reviewed\n", "name: Reviewed\noutput: found\n")
    assert [f for f, _ in _review_warnings(project, declared)] == ["form.keep", "form.go"]


GRANITE = """---
name: Built-in helpers
steps:
  - id: combine
    type: script
    script: collect_unique
    inputs:
      results: "{{ inputs.queries }}"
---
"""


def test_a_script_that_runs_nothing_is_an_error(project):
    """granite4.2:30b named "built-in script helpers" without a function: a
    name without one is run as a command, and the trial gave it a sample."""
    found = problems(project, GRANITE)
    assert [(p[0], p[1], p[2]) for p in found if p[2] == "script"] == [("error", "combine", "script")]
    message = next(p[3] for p in found if p[2] == "script")
    assert "no program 'collect_unique' on the PATH" in message and "no built-in scripts" in message


def test_a_script_file_or_a_program_is_no_error(project, tmp_path):
    import sys

    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "collect_unique.py").write_text("def collect_unique(results):\n    return results\n")
    assert not [p for p in problems(project, GRANITE) if p[2] == "script"]
    program = GRANITE.replace("script: collect_unique", f"script: '\"{sys.executable}\" -c \"print(1)\"'")
    assert not [p for p in problems(project, program.replace("collect_unique", "x")) if p[2] == "script"]


SEND_FLOW = """---
name: Send
inputs:
  - name: reply_to
    type: {input_type}
steps:
  - id: review
    type: hitl
    message: "Send?"
    form:
      - name: to
        type: text
  - id: send
    type: tool
    tool: smtp_send_email
    approve: true
    inputs:
      to_addresses: {to}
      subject: "Hi"
      body: "Text"
---
"""


@pytest.mark.parametrize("input_type, to, why", [
    ("text", '"{{ inputs.reply_to }}"', "flow input 'reply_to' is text, one value"),
    ("text", '"anna@example.com"', 'gets the text "anna@example.com"'),
    ("text", '"{{ inputs.reply_to }}, bob@example.com"', "text with a template in it is one text"),
])
def test_one_text_for_a_list_argument_is_an_error(project, input_type, to, why):
    """A run stopped at smtp_send_email: 'to_addresses: Input should be a
    valid list'; the check says so before the run, with the brackets."""
    found = problems(project, SEND_FLOW.format(input_type=input_type, to=to))
    errors = [m for s, step, f, m in found if f == "inputs.to_addresses"]
    assert len(errors) == 1 and why in errors[0] and "write it in brackets" in errors[0]


@pytest.mark.parametrize("input_type, to", [
    ("text", '["{{ inputs.reply_to }}"]'),
    ("list", '"{{ inputs.reply_to }}"'),
    ("text", '"{{ steps.review.to }}"'),  # known only when it runs
])
def test_a_list_or_an_unknown_value_is_left_alone(project, input_type, to):
    found = problems(project, SEND_FLOW.format(input_type=input_type, to=to))
    assert not [m for s, step, f, m in found if f == "inputs.to_addresses"]


UNATTENDED = """---
name: Mail chat
inputs:
  - name: reply_to
    type: text
steps:
  - id: send
    type: tool
    tool: smtp_send_email
    approve: true
    inputs:
      to_addresses: {to}
      subject: "Re"
      body: "{{{{ inputs.reply_to }}}}"
---
"""


def test_fixed_recipients_need_no_review(project):
    """A mail chat that always answers the same address: nobody but the
    flow's author chooses where it goes, so it may send unattended."""
    found = problems(project, UNATTENDED.format(to='["sof@example.com"]'))
    assert not [m for s, step, f, m in found if f == "approve"]


@pytest.mark.parametrize("to", ['["{{ inputs.reply_to }}"]', '"{{ steps.x.to }}"'])
def test_recipients_from_a_template_still_need_a_review(project, to):
    """An input can be set from outside (start_flow, a trigger's mail), a
    step's result by a model: a person sees the mail first."""
    found = problems(project, UNATTENDED.format(to=to))
    errors = [m for s, step, f, m in found if f == "approve"]
    assert len(errors) == 1 and "no review is needed" in errors[0] and 'to_addresses: ["you@example.com"]' in errors[0]


def test_a_key_written_twice_is_a_warning(project):
    """YAML keeps the lower one silently: 'every: 15m' above 'every: 2m'."""
    text = FLOW_OK.replace("    task_id: search\n", "    task_id: search\n    task_id: search\n")
    found = problems(project, text)
    assert ("warning", None, "steps[0].task_id",
            "'steps[0].task_id' is written twice: YAML keeps only the lower one, the upper is ignored. "
            "Remove one of them.") in found


def test_an_input_name_with_a_space_is_an_error_with_the_name_to_use(project):
    """'EMail Adresse' from the example inputs: {{ inputs.EMail Adresse }}
    is no template, and the check's own hint sent a builder into errors."""
    text = FLOW_OK.replace("steps:\n", 'inputs:\n  - name: "EMail Adresse"\n    type: text\nsteps:\n', 1)
    found = problems(project, text)
    errors = [m for s, step, f, m in found if f == "inputs.EMail Adresse"]
    assert len(errors) == 1 and "Name it 'email_adresse'" in errors[0] and 'label: "EMail Adresse"' in errors[0]


def test_a_form_field_name_with_a_space_is_an_error(project):
    text = FLOW_OK.replace("  - id: shout\n", '  - id: ask\n    type: hitl\n    message: "?"\n    form:\n'
                           '      - name: "Ihre Größe"\n        type: text\n  - id: shout\n', 1)
    errors = [m for s, step, f, m in problems(project, text) if f == "form.Ihre Größe" and "a name is" in m]
    assert len(errors) == 1 and "Name it 'ihre_groesse'" in errors[0]


def test_a_list_in_quotes_is_told_to_lose_them(project):
    """The editor once wrote a list back as Python text ("['a@b.de']"); the
    hint then put that text into brackets once more."""
    found = problems(project, SEND_FLOW.format(input_type="text", to='"[\'anna@example.com\']"'))
    errors = [m for s, step, f, m in found if f == "inputs.to_addresses"]
    assert len(errors) == 1 and 'write it without them: to_addresses: ["anna@example.com"]' in errors[0]
