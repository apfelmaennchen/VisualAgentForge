"""Build a flow tries a draft that passed the check on example inputs:
reading tools and its Python scripts run, agents, sending and reviews give
samples; what fails there is a problem for the next correction round."""

import json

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
      - id: chosen
        type: condition
        condition: steps.ok.decision == 'send'
        then:
          - id: send
            type: tool
            tool: smtp_send_email
            approve: true
            inputs:
              to_addresses: [a@example.com]
              subject: "{{{{ steps.draft.subject }}}}"
              body: "{{{{ steps.draft.subject }}}}"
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
                               "open_ones; samples for: draft × 2, ok × 2, send × 2; loops on their first 2 items. Items per step: read rows 4; open 3; each 2.")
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


def test_just_the_value_for_the_one_input_that_has_a_default():
    """qwen3.8 put the example path as the input's default, and the trial
    asked for 'name: value' lines though the flow has one input."""
    from types import SimpleNamespace

    from visual_agent_forge.backend.services.flows.flow_trial import parse_inputs

    fields = [SimpleNamespace(name="file", default="knowledge/transkript.txt")]
    assert parse_inputs("knowledge/transkript.txt", fields) == {"file": "knowledge/transkript.txt"}
    # A second input, "optional" in words but without required: false
    two = [SimpleNamespace(name="file", default=None), SimpleNamespace(name="meeting_date", default=None)]
    assert parse_inputs("knowledge/transkript.txt", two) == {"file": "knowledge/transkript.txt"}
    with pytest.raises(ValueError, match="name: value"):
        parse_inputs("knowledge/transkript.txt", [])


def test_a_sentence_with_a_colon_is_the_value():
    """'Bereite einen Workshop vor: einen Ablaufplan, …' read as YAML is a
    key no input has; the trial then said 'Ziel' is required (2026-12-06)."""
    from types import SimpleNamespace

    from visual_agent_forge.backend.services.flows.flow_trial import parse_inputs

    fields = [SimpleNamespace(name="ziel", label="Ziel", default=None)]
    goal = "Bereite einen Workshop vor: einen Ablaufplan und drei Übungen."
    assert parse_inputs(goal, fields) == {"ziel": goal}
    assert parse_inputs(f"ziel: {goal}", fields) == {"ziel": goal}
    assert parse_inputs("Ziel: kurz", fields) == {"ziel": "kurz"}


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


def test_failures_a_loop_collects_are_no_problems(workbench, monkeypatch):  # noqa: F811
    """qwen3.8:27b's Collect sources: two paywalls failed in the trial, inside
    a loop with on_error: collect, and came back as errors; it took a round
    to say they were fine. Now they are counted in the summary, and such a
    loop is tried on more items, so the steps after it get some data."""
    from visual_agent_forge.backend.forge.tools.library import trafilatura_tool

    # The first three are paywalls (nothing loads), the rest readable
    pages = {f"https://p.example/{i}": (b"x" * 2500 if i >= 3 else None) for i in range(6)}
    monkeypatch.setattr(trafilatura_tool, "validate_public_url", lambda url, project: None)
    monkeypatch.setattr(trafilatura_tool, "fetch_page", lambda url, project: pages[url])
    monkeypatch.setattr(trafilatura_tool.trafilatura, "extract", lambda page, **kwargs: page.decode())
    draft = """---
name: pages
inputs:
  - name: urls
    type: list
steps:
  - id: fetch
    type: loop
    over: "{{ inputs.urls }}"
    item_var: url
    on_error: collect
    steps:
      - id: page
        type: tool
        tool: scrape_website
        inputs:
          url: "{{ url }}"
  - id: good
    type: script
    script: good
    inputs:
      texts: "{{ steps.fetch }}"
---

```python
def good(texts):
    return [t for t in texts if isinstance(t, str)]
```
"""
    urls = ", ".join(f'"{u}"' for u in pages)
    result = run_tool(check_flow_draft, workbench.project, json_output=True, flow_text=f"````markdown\n{draft}````\n",
                      example_inputs=f"urls: [{urls}]").data
    assert result["errors"] == 0, result["report"]
    assert "failed and kept as error entries by the loop's on_error: page × 3" in result["trial"], result["trial"]
    assert "loops on their first 2 items (5 where on_error keeps failures)" in result["trial"]


def test_a_list_for_a_text_input_and_an_explicit_string():
    """gemma4:12b declared queries as textarea and got the example list as
    "['a', 'b']", which '{{ q | string }}' turned back into a list: the
    search tool refused it three rounds in a row."""
    from visual_agent_forge.backend.services.flows.input_resolver_service import InputResolverService
    from visual_agent_forge.schemas.flows import FormField, validate_form_values

    values = validate_form_values([FormField(name="q", type="textarea")], {"q": ["calling", "job crafting"]},
                                  use_defaults=True)
    assert values == {"q": "calling\njob crafting"}
    resolver = InputResolverService()
    assert resolver.resolve_value("{{ q | string }}", {"q": "['a', 'b']"}) == "['a', 'b']"
    assert resolver.resolve_value("{{ q }}", {"q": "['a', 'b']"}) == ["a", "b"]  # agent JSON stays data


def test_example_inputs_in_words_find_the_named_input():
    """The builder names 'EMail Adresse' email_adresse (label "EMail
    Adresse"); the person's example line still fills it."""
    from visual_agent_forge.backend.services.flows.flow_trial import parse_inputs
    from visual_agent_forge.schemas.flows import FormField

    fields = [FormField(name="email_adresse", type="text", label="EMail Adresse"), FormField(name="agent", type="text")]
    assert parse_inputs("EMail Adresse: sof@example.com\nAgent: trico", fields) == {
        "email_adresse": "sof@example.com", "agent": "trico"}
    assert parse_inputs("email_adresse: a@b.c", fields) == {"email_adresse": "a@b.c"}


def test_a_script_that_reads_a_loop_the_trial_cut_short_gets_a_warning(workbench, monkeypatch):  # noqa: F811
    """qwen3.8:27b's Collect sources (2026-11-26): its script compared the
    page texts with all URLs; the trial had read 5 of 24 pages, the script
    raised, and the error cost a correction round a real run would not
    have needed (a script that fails on its own data stays an error:
    test_what_only_the_data_shows_is_an_error_for_the_next_round)."""
    from visual_agent_forge.backend.forge.tools.library import trafilatura_tool

    pages = {f"https://p.example/{i}": b"x" * 2500 for i in range(8)}
    monkeypatch.setattr(trafilatura_tool, "validate_public_url", lambda url, project: None)
    monkeypatch.setattr(trafilatura_tool, "fetch_page", lambda url, project: pages[url])
    monkeypatch.setattr(trafilatura_tool.trafilatura, "extract", lambda page, **kwargs: page.decode())
    draft = """---
name: pages
inputs:
  - name: urls
    type: list
steps:
  - id: fetch
    type: loop
    over: "{{ inputs.urls }}"
    item_var: url
    on_error: collect
    steps:
      - id: page
        type: tool
        tool: scrape_website
        inputs:
          url: "{{ url }}"
  - id: pair
    type: script
    script: pair
    inputs:
      texts: "{{ steps.fetch }}"
      urls: "{{ inputs.urls }}"
---

```python
def pair(texts, urls):
    if len(texts) != len(urls):
        raise ValueError(f"results ({len(texts)}) and urls ({len(urls)}) do not match")
    return list(zip(urls, texts))
```
"""
    urls = ", ".join(f'"{u}"' for u in pages)
    result = run_tool(check_flow_draft, workbench.project, json_output=True, flow_text=f"````markdown\n{draft}````\n",
                      example_inputs=f"urls: [{urls}]").data
    assert "results (5) and urls (8) do not match" in result["report"], result["report"]
    assert "The trial ran loop 'fetch' on its first 5 of 8 items; a real run gives this script all of them" \
        in result["report"]
    assert result["errors"] == 0 and result["warnings"] == 1, result["report"]


def test_a_review_answers_with_its_defaults_rendered(invoices):
    """A review that prefills the list the step before made
    (default: "{{ steps.format }}") answered the trial with that text, not
    the list; a script that read the answer back failed on it, and
    inkling-2-mini lost two correction rounds (2026-11-27). The trial
    renders defaults as the real step does and reads a list field's lines
    back as a list."""
    draft = """---
name: list review
inputs:
  - name: file
    type: text
steps:
  - id: read
    type: tool
    tool: analyze_tabular_file
    inputs:
      file_path: "{{ inputs.file }}"
  - id: format
    type: script
    script: lines
    inputs:
      rows: "{{ steps.read.rows }}"
  - id: review
    type: hitl
    message: Check the list
    form:
      - name: text
        type: textarea
        default: "{{ steps.format }}"
      - name: keep
        type: list
        default: "{{ steps.format }}"
  - id: parse
    type: script
    script: parse
    inputs:
      text: "{{ steps.review.text }}"
      keep: "{{ steps.review.keep }}"
---

```python
def lines(rows):
    return "\\n".join(f"{r['kunde']} | {r['bezahlt']}" for r in rows)

def parse(text, keep):
    if "{{" in text or not isinstance(keep, list) or len(keep) != 4:
        raise ValueError(f"not the list: {text!r} {keep!r}")
    return [line.split(" | ") for line in text.splitlines()]
```
"""
    result = run_tool(check_flow_draft, invoices.project, json_output=True, flow_text=f"````markdown\n{draft}````\n",
                      example_inputs="file: rechnungen.csv").data
    assert result["errors"] == 0, result["report"]



def test_a_review_prefilled_with_json_gets_json_back(invoices):
    """A textarea prefilled with a JSON text ("{{ steps.merge.tasks_json }}")
    renders into a list; the form shows it as JSON, but the trial wrote one
    Python repr per line, the script reading the answer back failed on it,
    and inkling-2-mini lost both correction rounds (2026-11-27)."""
    draft = """---
name: json review
inputs:
  - name: file
    type: text
steps:
  - id: read
    type: tool
    tool: analyze_tabular_file
    inputs:
      file_path: "{{ inputs.file }}"
  - id: merge
    type: script
    script: as_json
    inputs:
      rows: "{{ steps.read.rows }}"
  - id: review
    type: hitl
    message: Check the list
    form:
      - name: tasks_json
        type: textarea
        default: |
          {{ steps.merge.tasks_json }}
  - id: parse
    type: script
    script: parse
    inputs:
      tasks_json: "{{ steps.review.tasks_json }}"
---

```python
import json

def as_json(rows):
    return {"tasks_json": json.dumps([{"kunde": r["kunde"]} for r in rows], indent=2)}

def parse(tasks_json):
    # the answer's JSON text is read as data by "{{ steps.review.tasks_json }}"
    if not isinstance(tasks_json, list) or len(tasks_json) != 4:
        raise ValueError(f"not the list: {tasks_json!r}")
    return tasks_json
```
"""
    result = run_tool(check_flow_draft, invoices.project, json_output=True, flow_text=f"````markdown\n{draft}````\n",
                      example_inputs="file: rechnungen.csv").data
    assert result["errors"] == 0, result["report"]


def test_a_form_default_is_shown_whole():
    """The form shows a default as the person gets to send it back: a list
    field's items a line each, structured data as JSON, never cut (the
    display of values cuts at 20,000 characters; a prefilled list sent back
    unchanged came back cut)."""
    from visual_agent_forge.schemas.flows import form_default_text

    tasks = [{"person": "Anna", "task": "x" * 30_000}]
    assert json.loads(form_default_text("textarea", tasks)) == tasks
    assert form_default_text("list", ["a", "b"]) == "a\nb"
    assert form_default_text("text", "as it is") == "as it is"
    assert form_default_text("number", 3) == 3


def test_a_whole_record_for_a_text_argument_is_an_error(workbench):  # noqa: F811
    """qwen3.8:27b (2026-11-27) named each hit `url` in the reading loop and
    passed the whole record as the URL: every page failed, the loop's
    on_error kept the failures, and the trial reported them as the pages'
    trouble, a hint. The record where text belongs is the flow's mistake:
    an error that names the field to take."""
    from visual_agent_forge.backend.services import bench_web
    from visual_agent_forge.backend.services.build_bench import TASKS

    def draft(argument):
        return f"""---
name: pages
inputs:
  - name: queries
    type: list
steps:
  - id: search
    type: loop
    over: "{{{{ inputs.queries }}}}"
    item_var: q
    steps:
      - id: hits
        type: tool
        tool: websearch
        inputs:
          query: "{{{{ q }}}}"
  - id: unique
    type: script
    script: unique
    inputs:
      found: "{{{{ steps.search }}}}"
  - id: read
    type: loop
    over: "{{{{ steps.unique }}}}"
    item_var: url
    on_error: collect
    steps:
      - id: page
        type: tool
        tool: scrape_website
        inputs:
          url: "{argument}"
---

```python
def unique(found):
    seen, out = set(), []
    for result in found:
        for r in result["results"]:
            if r["url"] not in seen:
                seen.add(r["url"])
                out.append(r)
    return out
```
"""

    queries = TASKS["sources"].example_inputs.split("queries: ", 1)[1].split("\n", 1)[0]
    with bench_web.fixed_web():
        wrong = run_tool(check_flow_draft, workbench.project, json_output=True,
                         flow_text=f"````markdown\n{draft('{{ url }}')}````\n", example_inputs=f"queries: {queries}").data
        right = run_tool(check_flow_draft, workbench.project, json_output=True,
                         flow_text=f"````markdown\n{draft('{{ url.url }}')}````\n",
                         example_inputs=f"queries: {queries}").data
    assert wrong["errors"] == 1, wrong["report"]
    assert "'url' of 'scrape_website' takes text, but got a whole record (fields: title, url, snippet)" \
        in wrong["report"] and "e.g. {{ url.url }}" in wrong["report"], wrong["report"]
    assert right["errors"] == 0, right["report"]


EMPTIED = """---
name: filter
inputs:
  - name: note
    type: text
    required: false
steps:
  - id: pages
    type: script
    script: pages
    execution_mode: python
    inputs:
      note: "{{ inputs.note }}"
  - id: keep
    type: script
    script: keep
    execution_mode: python
    inputs:
      got: "{{ steps.pages }}"
  - id: rate
    type: loop
    over: "{{ steps.keep.sources }}"
    item_var: src
    steps:
      - id: one
        type: script
        script: one
        execution_mode: python
        inputs:
          src: "{{ src }}"
---
```python
def pages(note):
    return %s

def keep(got):
    return {"sources": [g for g in got if isinstance(g, dict) and "error" not in g and g.get("useful")]}

def one(src):
    return src
```
"""


@pytest.mark.parametrize("pages, severity", [
    ('["a long page", "another page"]', "error"),  # text dropped as 'not a record'
    ('[{"error": "paywall"}, {"error": "dead link"}]', "warning"),  # every page failed: nothing to keep
    ('[{"page": "a"}, {"page": "b"}]', "warning"),  # records the filter (here: no 'error') keeps
    ("[]", "warning"),  # nothing came in
])
def test_a_filter_that_empties_a_list_with_real_items_is_an_error(workbench, pages, severity):
    """qwen4 (2026-12-05) and qwen3.8:27b (2026-11-27) dropped every page
    that was not a record, while scrape_website gives text; the rating loop
    got nothing, a hint said so, and no round followed: two built flows that
    did nothing. A script that empties a list of texts is an error naming
    it; empty input, a loop's error entries or records filtered by their
    values stay a hint (no unpaid invoice in the examples is no mistake)."""
    text = EMPTIED % pages
    result = run_tool(check_flow_draft, workbench.project, json_output=True,
                      flow_text=f"````markdown\n{text}````\n", example_inputs="note: x").data
    found = [line for line in result["report"].splitlines() if "loop 'rate' had nothing to go over" in line]
    assert len(found) == 1 and found[0].startswith(f"- {severity}"), result["report"]
    if severity == "error":
        assert "script 'keep' made an empty list out of the 2 texts it got" in found[0]
        # The result shows the person where the items went
        assert result["trial"].endswith("Items per step: pages 2; keep sources 0; rate 0.")


PLAN_TASK = """---
name: plan_goal
input_variables: [goal]
output_format: json
output_schema:
  type: object
  properties:
    tasks:
      type: array
      items:
        type: object
        properties:
          id: {type: string}
          depends_on: {type: array, items: {type: string}}
  required: [tasks]
---
Plan {{ goal }}
"""

PLAN_FLOW = """---
name: plan
inputs:
  - name: goal
    type: text
steps:
  - id: plan
    type: agent
    agent_id: vaf_builder
    task_id: plan_goal
    inputs:
      goal: "{{ inputs.goal }}"
  - id: format
    type: script
    script: format_plan
    inputs:
      plan: "{{ steps.plan }}"
---

```python
def format_plan(plan):
    ids = [t["id"] for t in plan["tasks"]]
    for t in plan["tasks"]:
        for d in t["depends_on"]:
            if d not in ids:
                raise ValueError(f"{t['id']} depends on unknown {d}")
    return ids
```
"""


def test_a_check_between_fields_of_a_sample_is_a_hint(workbench):  # noqa: F811
    """A planner's sample has an id and a dependency that never match; as
    an error a round loosened the right check into dropping unknown
    dependencies silently (qwen3.8:27b, 2026-12-06)."""
    result = run_tool(check_flow_draft, workbench.project, json_output=True,
                      flow_text=f"````markdown\n{PLAN_FLOW}````\n```markdown\n{PLAN_TASK}```",
                      example_inputs="goal: a workshop").data
    assert result["errors"] == 0, result["report"]
    assert "failed on a sample" in result["report"] and "do not loosen it" in result["report"]
