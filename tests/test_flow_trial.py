"""Build a flow tries a draft that passed the check on example inputs:
reading tools and its Python scripts run, agents, sending and reviews give
samples; what fails there is a problem for the next correction round."""

import pytest

from tool_helpers import run_tool, workbench  # noqa: F401
from visual_agent_forge.backend.forge.tools.library.flow_tools import check_flow_draft
from visual_agent_forge.backend.services.flows.flow_trial import Placeholder, sample_of_schema

TASK = """---
name: remind
input_variables: [customer]
output_format: json
output_schema:
  type: object
  properties:
    subject: {type: string}
    urgent: {type: boolean}
  required: [subject]
---
Write to {{ customer }}
"""

DRAFT = """---
name: reminders
inputs:
  - name: file
    type: text
steps:
  - id: read
    type: tool
    tool: analyze_tabular_file
    inputs:
      file_path: "{{{{ inputs.file }}}}"
  - id: open
    type: script
    script: open_ones
    inputs:
      rows: "{{{{ steps.read.rows }}}}"
  - id: each
    type: loop
    over: "{{{{ steps.open }}}}"
    item_var: row
    steps:
      - id: draft
        type: agent
        agent_id: vaf_builder
        task_id: remind
        inputs:
          customer: "{{{{ row.kunde }}}}"
      - id: ok
        type: hitl
        message: "{{{{ steps.draft.subject }}}}"
        form:
          - name: decision
            type: buttons
            options: [send, skip]
      - id: send
        type: tool
        tool: smtp_send_email
        approve: true
        inputs:
          to_addresses: [a@example.com]
          subject: "{{{{ steps.draft.subject }}}}"
          body: "{{{{ steps.ok.decision }}}}"
---

```python
def open_ones(rows):
    return [r for r in rows if r["{column}"] == "nein"]
```
"""


@pytest.fixture
def invoices(workbench):  # noqa: F811
    (workbench.root / "s1" / "child" / "rechnungen.csv").write_text(
        "kunde,bezahlt\nKrume,nein\nWeiss,ja\nBohne,nein\nKrume,nein\n", encoding="utf-8")
    return workbench


def check(project, draft, inputs="file: rechnungen.csv"):
    return run_tool(check_flow_draft, project, json_output=True, flow_text=f"````markdown\n{draft}````\n"
                    f"```markdown\n{TASK}```", example_inputs=inputs).data


def test_a_draft_that_runs_on_the_example_has_no_problems(invoices):
    result = check(invoices.project, DRAFT.format(column="bezahlt"))
    assert result["errors"] == 0 and result["report"] == "No problems found.", result["report"]
    # It says that it ran, and what for real (a quiet trial looked like none)
    assert result["trial"] == ("Trial run with the example inputs: ran for real: analyze_tabular_file, script "
                               "open_ones; samples for: draft × 2, ok × 2, send × 2; loops on their first 2 items.")
    assert result["tool_notes"][0].startswith("analyze_tabular_file: {rows: [{'_row': n")
    assert result["tool_notes"][1] == "smtp_send_email: text: a confirmation (to whom, which subject)"
    assert check(invoices.project, DRAFT.format(column="bezahlt"), inputs="")["trial"] == ""


def test_what_only_the_data_shows_is_an_error_for_the_next_round(invoices):
    # The CSV has no column 'paid': the check cannot know, the trial finds it in the script
    result = check(invoices.project, DRAFT.format(column="paid"))
    assert result["errors"] == 1
    assert "Trial run with the example inputs: step 'open' failed:" in result["report"] and "paid" in result["report"]


def test_a_loop_over_nothing_and_missing_inputs_are_hints(invoices):
    empty = DRAFT.format(column="bezahlt").replace('== "nein"', '== "never"')
    result = check(invoices.project, empty)
    assert result["errors"] == 0 and "loop 'each' had nothing to go over" in result["report"]
    result = check(invoices.project, DRAFT.format(column="bezahlt"), inputs="document: rechnungen.csv")
    assert result["errors"] == 0 and "not started" in result["report"] and "file" in result["report"]


def test_just_the_value_when_the_flow_asks_for_one_thing(invoices):
    # Written as the person thinks of it: the file, not "file: ..."
    assert check(invoices.project, DRAFT.format(column="paid"), inputs="rechnungen.csv")["errors"] == 1
    assert check(invoices.project, DRAFT.format(column="bezahlt"), inputs="rechnungen.csv")["report"] == \
        "No problems found."


def test_no_trial_without_example_inputs_or_with_check_errors(invoices):
    assert "Trial run" not in check(invoices.project, DRAFT.format(column="paid"), inputs="")["report"]
    broken = DRAFT.format(column="paid").replace("analyze_tabular_file", "analyze_table_file")
    assert "Trial run" not in check(invoices.project, broken)["report"]


def test_samples_follow_the_shapes():
    assert sample_of_schema({"type": "object", "properties": {"n": {"type": "integer"}, "tags": {
        "type": "array", "items": {"type": "string"}}, "ok": {"type": "boolean"}}}, "s") == {
        "n": 0, "tags": ["(s.tags[0])"], "ok": False}
    unknown = Placeholder("(x)")
    assert unknown.anything.deeper == "(x).anything.deeper" and list(unknown) == ["(x)[0]"]
    assert not unknown > 3 and int(unknown) == 0
