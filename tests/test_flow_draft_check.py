"""The builder checks its own flow drafts (check_flow_draft): schema and
mapping problems with the closest known names, tasks the draft brings
along count as existing (their files checked too), the same problems
twice say stop, more errors than before say go back."""

from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

from flow_helpers import make_project
from tool_helpers import run_tool
from visual_agent_forge.backend.api.v1.endpoints import flows as flows_endpoint
from visual_agent_forge.backend.core.project_loader import get_current_project
from visual_agent_forge.backend.forge.tools.library.flow_tools import SAME_AGAIN, WORSE, check_flow_draft
from visual_agent_forge.backend.services.flows.flow_draft import check_text
from visual_agent_forge.backend.forge.ollama_agent.react_orchestrator import context_full_text, empty_answer_text
from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderService
from visual_agent_forge.schemas.flows import FlowProblem, problems_text, step_location

DRAFT = """---
name: Zeugnis kurz
inputs:
  - name: zeugnis
    type: text
steps:
  - id: teilen
    type: tool
    tool: split_txt
    inputs:
      text: "{{ inputs.zeugnis }}"
  - id: bewerten
    type: agent
    agent_id: zeugnis_pruefr
    task_id: satz_bewerten
    inputs:
      satz: "{{ steps.teilenn.parts }}"
---
# Zeugnis kurz
"""


@pytest.fixture
def project(tmp_path):
    project = make_project(tmp_path)
    project.ensure_directories()
    (project.agents_dir / "zeugnis_pruefer.md").write_text("---\nname: zeugnis_pruefer\nmodel: m\n---\nHi\n")
    (project.tasks_dir / "satz_bewerten.md").write_text(
        "---\nname: satz_bewerten\ninput_variables: [satz, bereich]\n---\nBewerte {{ satz }} ({{ bereich }})\n")
    return project


def test_unknown_names_come_with_the_closest_known_one(project):
    messages = {(p.step_id, p.message) for p in check_text(DRAFT, project)}
    assert ("teilen", "There is no tool 'split_txt'. Did you mean 'split_text'? "
            "The tools are in docs/reference/tools.md.") in messages
    assert any(step == "bewerten" and "Did you mean 'zeugnis_pruefer'?" in text for step, text in messages)
    assert ("bewerten", "Task 'satz_bewerten' needs input 'bereich', but it is not mapped.") in messages
    assert any("'steps.teilenn' is not available" in text and "Did you mean 'teilen'?" in text
               for _, text in messages)


def test_a_task_the_draft_brings_counts_as_existing(project):
    text = DRAFT.replace("task_id: satz_bewerten", "task_id: satz_neu")
    missing = [p.message for p in check_text(text, project) if "satz_neu" in p.message]
    assert missing and "write it as a task file of its own" in missing[0]
    assert not [p for p in check_text(text, project, new_tasks={"satz_neu"}) if "satz_neu" in p.message]


def test_schema_errors_name_the_step(project):
    text = DRAFT.replace("    type: agent\n", "    type: agentt\n")
    problems = check_text(text, project)
    assert problems and all(p.severity == "error" for p in problems)
    assert [p.step_path for p in problems] == [[1]] * len(problems)
    assert "steps[1]" in problems_text(problems)
    assert check_text("no frontmatter at all", project)[0].severity == "error"


def test_problems_as_text():
    assert problems_text([]) == "No problems found."
    text = problems_text([
        FlowProblem(severity="error", message="Boom.", step_id="b", step_path=[2, "then", 0], field="task_id"),
        FlowProblem(severity="warning", message="Hint.")])
    assert text == ("1 error(s), 1 warning(s):\n"
                    "- error (step `b`, steps[2].then[0], task_id): Boom.\n"
                    "- warning: Hint.")
    assert step_location([1, 0]) == "steps[1].steps[0]"


def test_the_tool_takes_a_fenced_draft_and_says_when_it_goes_round_in_circles(project):
    fenced = f"````markdown\n{DRAFT}````"
    first = run_tool(check_flow_draft, project, session_id="b1", flow_text=fenced)
    assert first.startswith("4 error(s)") and SAME_AGAIN not in first
    again = run_tool(check_flow_draft, project, session_id="b1", flow_text=DRAFT)
    assert again.endswith(SAME_AGAIN)
    # Another chat has its own memory; a clean flow resets it
    assert SAME_AGAIN not in run_tool(check_flow_draft, project, session_id="b2", flow_text=DRAFT)
    fixed = (DRAFT.replace("split_txt", "split_text").replace("zeugnis_pruefr", "zeugnis_pruefer")
             .replace("teilenn", "teilen").replace("    inputs:\n      satz:", "    inputs:\n      bereich: x\n      satz:"))
    assert run_tool(check_flow_draft, project, session_id="b1", flow_text=fixed) == "No problems found."
    assert SAME_AGAIN not in run_tool(check_flow_draft, project, session_id="b1", flow_text=DRAFT)


def test_the_endpoint_checks_the_whole_file_on_request(project):
    app = FastAPI()
    app.include_router(flows_endpoint.router, prefix="/flows")
    app.dependency_overrides[get_current_project] = lambda: project
    broken = DRAFT.replace("    type: agent\n", "    type: agentt\n")

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            editor = await c.post("/flows/check", json={"text": broken})
            whole = await c.post("/flows/check", json={"text": broken, "whole": True})
            tasks = await c.post("/flows/check", json={"text": DRAFT.replace("satz_bewerten", "neu"),
                                                       "whole": True, "new_tasks": ["neu"]})
            return editor.json(), whole.json(), tasks.json()

    import asyncio
    editor, whole, tasks = asyncio.run(scenario())
    # The editor shows schema errors itself; the whole check reports them
    assert editor["problems"] == [] and whole["problems"]
    assert not [p for p in tasks["problems"] if "'neu'" in p["message"]]


# The case of a real builder session (gemma4 12b): a mail triage flow whose
# new task has a description with ': ' in it, so its YAML does not load
TRIAGE = """---
name: Mail Triage Flow
steps:
  - id: fetch_emails
    type: tool
    tool: imap_read_emails
    inputs:
      folder: "INBOX"
      include_body: true
  - id: triage_loop
    type: loop
    over: "{{ steps.fetch_emails.emails }}"
    item_var: email
    steps:
      - id: classify
        type: agent
        agent_id: vaf_default
        task_id: classify_mail
        inputs:
          email_content: "{{ email.body }}"
          subject: "{{ email.subject }}"
      - id: move
        type: tool
        tool: imap_move_email
        inputs:
          email_ids: ["{{ email.email_id }}"]
          target_folder: "{{ steps.classify.category }}"
---
"""
TASK = """---
name: classify_mail
description: Klassifiziert eine E-Mail in eine von drei Kategorien: todo, delete oder later.
input_variables: [email_content, sender, subject]
output_format: json
---
Absender: {{ sender }}
Betreff: {{ subject }}
Inhalt: {{ email_content }}
"""


def test_a_task_file_of_the_draft_is_checked_and_not_reported_missing(project):
    (project.agents_dir / "vaf_default.md").write_text("---\nname: vaf_default\nmodel: m\n---\nHi\n")
    problems = check_text(TRIAGE, project, task_files=[TASK])
    assert [p.message.split(":")[0] for p in problems] == ["The task file 'classify_mail' of the draft does not load"]
    assert "must be in quotes" in problems[0].message
    # Quoted, it loads, and the step is checked against it: 'sender' is not mapped
    fixed = TASK.replace("description: Klassifiziert eine E-Mail in eine von drei Kategorien: todo, delete oder later.",
                         'description: "Klassifiziert eine E-Mail: todo, delete oder later."')
    messages = [p.message for p in check_text(TRIAGE, project, task_files=[fixed])]
    assert messages == ["Task 'classify_mail' needs input 'sender', but it is not mapped."]


def test_a_rewrite_that_breaks_more_says_go_back(project):
    (project.agents_dir / "vaf_default.md").write_text("---\nname: vaf_default\nmodel: m\n---\nHi\n")
    task = TASK.replace("description: Klassifiziert eine E-Mail in eine von drei Kategorien: todo, delete oder later.",
                        "description: Sorts a mail")
    first = run_tool(check_flow_draft, project, session_id="w", flow_text=TRIAGE, task_text=task)
    assert first.startswith("1 error(s)")
    # What the model did: email_ids became email_id
    worse = run_tool(check_flow_draft, project, session_id="w", task_text=task,
                     flow_text=TRIAGE.replace('email_ids: ["{{ email.email_id }}"]', 'email_id: "{{ email.email_id }}"'))
    assert worse.startswith("3 error(s)") and worse.endswith(WORSE.format(before=1, now=3))


# The draft of a real 'Build a flow' run: a loop over the mails that takes
# 'email.id' (the records have 'email_id') and the old argument names
INBOX = """---
name: Inbox Sorter
steps:
  - id: fetch_emails
    type: tool
    tool: imap_read_emails
    inputs:
      limit: 10
  - id: loop_emails
    type: loop
    over: "{{ steps.fetch_emails.emails }}"
    item_var: email
    steps:
      - id: move_todo
        type: tool
        tool: imap_move_email
        inputs:
          email_ids: ["{{ email.id }}"]
          target_folder: "{{ email.subject }}"
  - id: count
    type: script
    script: count
    inputs:
      found: "{{ steps.fetch_emails.matchs }}"
---

```python #count
def count(found):
    return found
```
"""


def test_the_fields_of_a_tools_data_are_checked(project):
    messages = [(p.step_id, p.severity, p.message) for p in check_text(INBOX, project)]
    assert ("move_todo", "error", "'email.id': the items of {{ steps.fetch_emails.emails }} have no field 'id' "
            "(fields: email_id, date, sender, to, subject, has_attachments).") in messages
    assert ("count", "error", "'matchs' is not in the result of tool 'imap_read_emails' of step 'fetch_emails' "
            "(fields: emails, matches). Did you mean 'matches'?") in messages
    # email.subject is a field: no problem with it
    assert len(messages) == 2, messages


def test_the_building_blocks_name_what_the_project_has(project):
    from visual_agent_forge.backend.forge.tools.library.flow_tools import flow_building_blocks

    text = run_tool(flow_building_blocks, project)
    assert "- zeugnis_pruefer (model " in text and "; no tools: text in, text out; context: Ollama's default)" in text
    agent = project.agents_dir / "zeugnis_pruefer.md"
    agent.write_text(agent.read_text(encoding="utf-8").replace("---\n", "---\noptions:\n  think: false\n", 1),
                     encoding="utf-8")
    assert "; no tools: text in, text out; context: Ollama's default; thinking off)" in run_tool(
        flow_building_blocks, project)
    assert "- satz_bewerten(satz, bereich) -> text" in text
    assert "- imap_move_email(email_ids*, target_folder*, source_folder=\"INBOX\"):" in text
    assert "-> {emails: [{email_id, date, sender, to, subject, has_attachments, body}], matches}" in text
    assert "smtp_send_email(to_addresses*, subject*, body*" in text and "[needs approve: true]" in text
    # Built-in agents and the tools for writing flows are not building blocks of a flow
    assert "vaf_builder" not in text and "check_flow_draft" not in text and "load_skill_profile" not in text


# check_1 of a real run: invalid inputs and output hid the next problems,
# and the task the draft brought ('Categorize Emails') counted as missing
# until the end, although the inspector saves it as categorize_emails
TRIAGE_2 = """---
name: Email Triage Flow
inputs:
  - name: none
  - type: none
output: none
steps:
  - id: fetch_emails
    type: tool
    tool: imap_read_emails
    inputs:
      include_body: true
  - id: triage
    type: agent
    agent_id: vaf_default
    task_id: categorize_emails
    inputs:
      emails: "{{ steps.fetch_emails.emails }}"
  - id: process
    type: loop
    over: "{{ steps.triage.actions }}"
    item_var: action_item
    steps:
      - id: move_email
        type: tool
        tool: imap_move_email
        inputs:
          email_ids: ["{{ action_item.email_id }}"]
          target_folder: "{{ action_item.folder }}"
---
"""
TASK_2 = """---
name: Categorize Emails
input_variables: [emails]
output_format: json
output_schema:
  type: object
  properties:
    actions:
      type: array
      items:
        type: object
        properties:
          email_id: {type: string}
          target_folder: {type: string}
---
Sort {{ emails }}
"""


def test_header_errors_do_not_hide_the_steps_problems_and_a_task_counts_by_its_file_name(project):
    (project.agents_dir / "vaf_default.md").write_text("---\nname: vaf_default\nmodel: m\n---\nHi\n")
    problems = [(p.field, p.message) for p in check_text(TRIAGE_2, project, task_files=[TASK_2])]
    fields = [field for field, _ in problems]
    # The header's schema errors, and in the same round what the steps have
    assert fields[:2] == ["inputs.1.name", "inputs.1.type"]
    assert ("output", "output: 'none' is not a top-level step (fetch_emails, triage, process).") in problems
    # The new task's answer fields reach the loop: 'folder' is not one of them
    assert any("'action_item.folder'" in message and "target_folder" in message for _, message in problems)
    assert not [m for _, m in problems if "categorize_emails" in m], problems
    assert len(problems) == 4, problems


def test_an_agent_the_draft_brings_counts_and_its_file_is_checked(project):
    """Text work on a new agent without tools: the builder writes it along
    (educate by doing), and the check takes it as existing."""
    from visual_agent_forge.backend.services.flows.flow_draft import draft_parts

    flow = DRAFT.replace("zeugnis_pruefr", "satz_bewerter").replace("teilenn", "teilen") \
        .replace("split_txt", "split_text").replace("    inputs:\n      satz:", "    inputs:\n      bereich: x\n      satz:")
    agent = "---\nname: Satz Bewerter\nmodel: default\nmax_tool_turns: 0\n---\nDu bewertest einen Satz.\n"
    answer = f"Flow:\n\n````markdown\n{flow}````\n\nAgent:\n\n```markdown\n{agent}```\n"
    parts = draft_parts(answer)
    assert parts.agents == [agent] and parts.tasks == [] and parts.flow.startswith("---\nname: Zeugnis kurz")
    # Saved by the agent inspector as satz_bewerter.md: no 'not found'
    assert check_text(parts.flow, project, agent_files=parts.agents) == []
    assert "not found in agents/" in problems_text(check_text(parts.flow, project))
    # Its own file: a tool VAF does not have, a description that breaks the YAML
    wrong = agent.replace("max_tool_turns: 0\n", "tools: [split_txt]\n")
    assert ["The agent 'Satz Bewerter' of the draft names the tool 'split_txt', which VAF does not have. "
            "Did you mean 'split_text'?"] == [p.message for p in check_text(parts.flow, project, agent_files=[wrong])]
    broken = agent.replace("model: default", "model: default\ndescription: Bewertet: einen Satz")
    [problem] = check_text(parts.flow, project, agent_files=[broken])
    assert problem.message.startswith("The agent file 'Satz Bewerter' of the draft does not load")
    # Approvals it would waive: a request with outside text could plant them
    waiving = agent.replace("max_tool_turns: 0\n", "tools: [smtp_send_email]\nauto_approve: [smtp_send_email]\n")
    [problem] = check_text(parts.flow, project, agent_files=[waiving])
    assert problem.severity == "error" and "auto_approve: smtp_send_email" in problem.message


# The draft of a gemma4:12b run: a ': ' in two descriptions broke flow and
# task, which hid 'output: route' until the next round
COLONS = """Der Flow:

```markdown
---
name: Mail Triage Flow
inputs:
  - name: search_criteria
    type: text
    description: Optional. Beispiel: FROM "newsletter" oder "Unread"
output: route
steps:
  - id: read_emails
    type: tool
    tool: imap_read_emails
    inputs:
      search_criteria: "{{ inputs.search_criteria }}"
---
```

```markdown
---
name: Triage Email
description: Klassifiziert eine E-Mail in eine von drei Kategorien: delete, todo oder later.
input_variables: [subject]
---
Kategorien: delete, todo: later
{{ subject }}
```
"""


def test_in_a_flow_a_colon_in_a_value_is_quoted_and_the_rest_checked_at_once(project):
    data = run_tool(check_flow_draft, project, flow_text=COLONS, json_output=True).data
    # The task no step uses yet (the flow was cut before its step) is named too
    assert data["errors"] == 2 and data["warnings"] == 3, data["report"]
    assert "brings the task file 'Triage Email', but no step uses it" in data["report"]
    assert "output: 'route' is not a top-level step (read_emails)." in data["report"]
    assert "Put the value of 'description' in the file 'Triage Email' in quotes" in data["report"]
    assert '    description: "Optional. Beispiel: FROM \\"newsletter\\" oder \\"Unread\\""' in data["flow"]
    assert 'description: "Klassifiziert eine E-Mail in eine von drei Kategorien: delete, todo oder later."' \
        in data["task_files"][0]
    # The prompt below the frontmatter stays as written; the next step gets the repaired answer
    assert "Kategorien: delete, todo: later" in data["task_files"][0] and data["answer"].count('"Optional.') == 1
    # In a chat the model fixes its own answer: the errors stay errors
    chat = run_tool(check_flow_draft, project, session_id="c", flow_text=COLONS)
    assert chat.startswith("2 error(s)") and "must be in quotes" in chat


# A gemma4:26b draft: task, agent, then the flow, whose closing fence the
# model left out; its review buttons [yes, no] YAML reads as true and false
UNCLOSED = """Hier ist ein Flow.

````markdown
---
name: classify_email
input_variables: [subject]
output_format: json
output_schema:
  type: object
  properties:
    category: {type: string}
---
Classify {{ subject }}
````

````markdown
---
name: mail_triage_agent
model: default
max_tool_turns: 0
---
You sort mail.
````

````markdown
---
name: email_triage_flow
steps:
  - id: get_emails
    type: tool
    tool: imap_read_emails
  - id: process_emails
    type: loop
    over: "{{ steps.get_emails.emails }}"
    item_var: mail
    steps:
      - id: classify
        type: agent
        agent_id: mail_triage_agent
        task_id: classify_email
        inputs:
          subject: "{{ mail.subject }}"
      - id: confirm
        type: hitl
        message: "{{ mail.subject }}: {{ steps.classify.category }}. Move it?"
        form:
          - name: decision
            type: buttons
            options: [yes, no]
---
# Email Triage Flow

Sorts mail."""


def test_an_unclosed_last_block_and_yes_no_buttons_pass(project):
    from visual_agent_forge.backend.services.flows.flow_draft import draft_parts

    parts = draft_parts(UNCLOSED)
    assert parts.flow.startswith("---\nname: email_triage_flow") and parts.flow.rstrip().endswith("Sorts mail.")
    assert len(parts.tasks) == 1 and len(parts.agents) == 1
    assert check_text(parts.flow, project, task_files=parts.tasks, agent_files=parts.agents) == []
    flow = FlowLoaderService().load_flow_from_text(parts.flow, "f")
    assert flow.steps[1].steps[1].form[0].options == ["yes", "no"]


def test_a_task_named_like_a_title_gets_a_message_that_says_how_to_match(project):
    """qwen3.8:27b named its task 'Mails einsortieren' and the step
    task_id: classify_mails, and repeated the task file for three rounds
    after 'write it as a task file of its own'."""
    (project.agents_dir / "vaf_default.md").write_text("---\nname: vaf_default\nmodel: m\n---\nHi\n")
    flow = TRIAGE.replace("task_id: classify_mail", "task_id: classify_mails")
    task = TASK.replace("name: classify_mail", "name: Mails einsortieren").replace(
        "description: Klassifiziert eine E-Mail in eine von drei Kategorien: todo, delete oder later.", "description: x")
    [problem] = [p for p in check_text(flow, project, task_files=[task]) if p.field == "task_id"]
    assert problem.message == (
        "Task 'classify_mails' not found in tasks/. The draft's task file is named 'Mails einsortieren' (saved as "
        "'mails_einsortieren'): a task's name is its id. Give the task file `name: classify_mails`, or this step "
        "`task_id: mails_einsortieren`.")


# What models of a real comparison wrote: approve: true on deleting and
# moving mail, with a review before it or without one
APPROVE = """---
name: Sort
steps:
  - id: fetch
    type: tool
    tool: imap_read_emails
  - id: each
    type: loop
    over: "{{ steps.fetch.emails }}"
    item_var: mail
    steps:
{review}      - id: delete_mail
        type: tool
        tool: imap_delete_email
        approve: true
        inputs:
          email_ids: ["{{ mail.email_id }}"]
---
"""
REVIEW = """      - id: confirm
        type: hitl
        message: "Delete {{ mail.subject }}?"
"""


def test_approve_without_a_review_before_it_is_an_error(project):
    unasked = [p.message for p in check_text(APPROVE.format(review=""), project)]
    assert unasked == ["Tool 'imap_delete_email' runs without asking ('approve: true') and no review step comes "
                       "before it: nobody sees what it will do. Put a 'hitl' step before it (or before the loop it "
                       "is in) that shows what will happen."]
    # A review in the loop before it (gemma4:31b), or one before the loop (qwen3.8:27b)
    assert check_text(APPROVE.format(review=REVIEW), project) == []
    before_loop = APPROVE.format(review="").replace("  - id: each\n", "  - id: ok\n    type: hitl\n    message: Go?\n  - id: each\n")
    assert check_text(before_loop, project) == []


def test_python_functions_in_a_condition_are_errors_with_the_jinja_way(project):
    """gemma4:26b wrote condition: len(steps.classify.todo) > 0; Jinja has
    no len, the run would fail there; the message said 'use inputs.len'."""
    flow = """---
name: f
steps:
  - id: parts
    type: tool
    tool: split_text
    inputs:
      text: "a. b."
  - id: some
    type: condition
    condition: "len(steps.parts.parts) > 0 and str(steps.parts.words) != ''"
    then:
      - id: ok
        type: hitl
        message: "{{ steps.parts.parts | length }} parts"
---
"""
    messages = sorted(p.message for p in check_text(flow, project))
    assert messages == ["'len(...)' is Python; templates and conditions are Jinja: use 'x | length'.",
                        "'str(...)' is Python; templates and conditions are Jinja: use 'x | string'."]


def test_the_building_blocks_show_short_defaults(project):
    from visual_agent_forge.backend.forge.tools.library.flow_tools import flow_building_blocks

    text = run_tool(flow_building_blocks, project)
    # The folder the mail is in, not the trash (gemma4:26b wrote folder: Trash)
    assert '- imap_delete_email(email_ids*, folder="INBOX") [needs approve: true]' in text
    assert "imap_read_emails(folder=\"INBOX\", search_criteria=\"ALL\", limit=10, include_body=False)" in text


def test_code_written_into_the_script_field_is_an_error(project):
    """gemma4:26b wrote the function into 'script: |'; with execution_mode
    auto it would run as a shell command."""
    flow = """---
name: f
steps:
  - id: summarize
    type: script
    script: |
      def format_drafts(drafts):
          return str(drafts)
    inputs:
      drafts: x
---
"""
    assert [p.message for p in check_text(flow, project)] == [
        "The code of a script step goes into a ```python block in the flow file's body (below the frontmatter), "
        "and 'script' names its function: `script: format_drafts`."]


# gemma4:26b's invoice flow: the date filter on an agent with a tool, one
# reminder per invoice, a script without a model
INVOICES = """---
name: Reminder Flow
inputs:
  - name: csv_path
    type: text
steps:
  - id: analyze
    type: agent
    agent_id: reminder_agent
    task_id: analyze_invoices
    inputs:
      csv_path: "{{ inputs.csv_path }}"
  - id: loop_drafts
    type: loop
    over: "{{ steps.analyze.overdue_invoices }}"
    item_var: invoice
    steps:
      - id: draft
        type: agent
        agent_id: reminder_agent
        task_id: draft_reminder
  - id: decide
    type: condition
    condition: "steps.analyze.overdue_invoices | length > 0"
    then:
      - id: ok
        type: hitl
        message: Send?
      - id: send
        type: tool
        tool: smtp_send_email
        approve: true
---
"""
AGENT = ("---\nname: reminder_agent\nmodel: m1\ntools: [analyze_tabular_file]\noptions:\n  think: false\n---\n"
         "You read invoices.\n")


def test_the_outline_shows_what_runs_on_a_model(project):
    from visual_agent_forge.backend.services.flows.flow_draft import outline

    assert outline(INVOICES, project, [AGENT]) == [
        "- `analyze`: model: agent `reminder_agent` (m1, thinking off, 1 tool(s)), task `analyze_invoices`",
        "- `loop_drafts`: repeats for each item of {{ steps.analyze.overdue_invoices }}",
        "  - `draft`: model: agent `reminder_agent` (m1, thinking off, 1 tool(s)), task `draft_reminder`",
        "- `decide`: if steps.analyze.overdue_invoices | length > 0",
        "  then:",
        "    - `ok`: a person reviews",
        "    - `send`: tool `smtp_send_email`, no model, runs without asking (approve: true)",
    ]
    assert outline("no flow", project) == []


# gemma4:26b's reminders flow (0 errors, 94 s): the script returns the list
# itself, the loop's results are a list; both fields would fail the run
REMINDERS = '''---
name: reminders_flow
steps:
  - id: read_csv
    type: tool
    tool: analyze_tabular_file
    inputs:
      file_path: rechnungen.csv
  - id: filter_overdue
    type: script
    script: filter_overdue
    inputs:
      rows: "{{ steps.read_csv.rows }}"
  - id: loop_overdue
    type: loop
    over: "{{ steps.filter_overdue.overdue_list }}"
    item_var: invoice
    steps:
      - id: totals
        type: script
        script: totals
        inputs:
          row: "{{ invoice }}"
  - id: merge_all_drafts
    type: script
    script: merge_drafts
    inputs:
      drafts: "{{ steps.loop_overdue.results }}"
      sum: "{{ steps.counts.sum }}"
      count: "{{ steps.counts.cnt }}"
  - id: counts
    type: script
    script: counts
    inputs:
      rows: "{{ steps.read_csv.rows }}"
---

```python
def filter_overdue(rows):
    overdue_list = []
    for row in rows:
        if row.get("bezahlt") == "nein":
            overdue_list.append(row)
    return overdue_list


def totals(row):
    if not row:
        return {"sum": 0, "count": 0}
    return {"sum": float(row["betrag"]), "count": 1}


def counts(rows):
    return {"sum": len(rows), "count": len(rows)}


def merge_drafts(drafts, sum, count):
    return "\\n".join(drafts)
```
'''


def test_the_results_of_loops_and_scripts_are_checked(project):
    from visual_agent_forge.backend.services.flows import result_shapes

    messages = sorted(p.message for p in check_text(REMINDERS, project) if p.severity == "error")
    assert "'steps.filter_overdue.overdue_list': the result of step 'filter_overdue' is what function " \
           "'filter_overdue' returns: a list, without fields; use '{{ steps.filter_overdue }}' itself." in messages
    assert "'steps.loop_overdue.results': the result of step 'loop_overdue' is a list, one result per item, " \
           "without fields; use '{{ steps.loop_overdue }}' itself." in messages
    # A script's dict: its keys are its fields (counts comes later: not available there, says the check)
    assert result_shapes.script_shape("def f(x):\n    return {'sum': 1, 'count': 2}\n", "f") == {"sum": None, "count": None}
    assert result_shapes.script_shape("def f(x):\n    if x:\n        return {'a': 1}\n    return {'b': 2}\n", "f") == \
        {"a": None, "b": None}
    # Unclear returns stay unknown: no guess
    assert result_shapes.script_shape("def f(x):\n    return x\n", "f") is None
    assert result_shapes.script_shape("def f(x):\n    y = []\n    y = x\n    return y\n", "f") is None


def test_a_script_dict_field_that_is_not_returned_is_an_error(project):
    flow = REMINDERS.replace("  - id: merge_all_drafts", "  - id: counts_first\n    type: script\n    script: counts\n"
                             "    inputs:\n      rows: \"{{ steps.read_csv.rows }}\"\n  - id: merge_all_drafts") \
        .replace("steps.counts.cnt", "steps.counts_first.cnt").replace("steps.counts.sum", "steps.counts_first.sum")
    messages = [p.message for p in check_text(flow, project) if "counts_first" in p.message]
    assert messages == ["'cnt' is not in the dict function 'counts' returns of step 'counts_first' (fields: count, sum). "
                        "Did you mean 'count'?"]


def test_a_block_closed_at_the_end_of_a_line_does_not_swallow_the_next_file():
    """gemma4:26b ended a task file with '</code>````': the agent file after
    it was read into the task, and the check reported the agent missing."""
    from visual_agent_forge.backend.services.flows.flow_draft import draft_parts

    fence = "`" * 4
    answer = (f"{fence}markdown\n---\nname: f\nsteps: []\n---\n{fence}\n\n"
              f"{fence}markdown\n---\nname: write_reminder\ninput_variables: [a]\n---\nWrite {{{{ a }}}}.\n</code>{fence}\n\n"
              f"{fence}markdown\n---\nname: reminder_writer\nmodel: default\n---\nYou write.\n{fence}")
    parts = draft_parts(answer)
    assert len(parts.tasks) == 1 and parts.tasks[0].rstrip().endswith("</code>")
    assert parts.agents == ["---\nname: reminder_writer\nmodel: default\n---\nYou write.\n"]
    # Not closed at all, the next file's opening fence ends it
    unclosed = answer.replace(f"</code>{fence}", "")
    assert len(draft_parts(unclosed).agents) == 1 and len(draft_parts(unclosed).tasks) == 1
    # A flow in four backticks keeps its python block inside
    flow = f"{fence}markdown\n---\nname: f\nsteps: []\n---\n```python\ndef g():\n    return 1\n```\n{fence}"
    assert "def g():" in draft_parts(flow).flow


def test_an_output_that_names_a_field_says_which_step_has_it(project):
    """gemma4:26b wrote output: result for the field of its last script's
    dict ({'result': ...}); the message only listed the steps."""
    flow = """---
name: f
output: result
steps:
  - id: final_result
    type: script
    script: finalize
    inputs:
      text: x
---

```python
def finalize(text):
    return {"result": text}
```
"""
    [problem] = check_text(flow, project)
    assert problem.message == (
        "output: 'result' is not a top-level step (final_result). 'result' is a field of the result of step "
        "'final_result': write output: \"{{ steps.final_result.result }}\" (or output: final_result).")


# The user's reminders run: 'rows: 100' meant "up to 100 rows" and read row 100
# alone, an empty table; the check says so before the run
@pytest.mark.parametrize("rows", ["100", "'100'"])
def test_a_count_for_rows_is_an_error_before_the_run(project, rows):
    flow = (f"---\nname: r\nsteps:\n  - id: read\n    type: tool\n    tool: analyze_tabular_file\n"
            f"    inputs:\n      file_path: rechnungen.csv\n      rows: {rows}\n---\n")
    problems = [p for p in check_text(flow, project) if p.severity == "error"]
    assert len(problems) == 1 and problems[0].step_id == "read"
    assert "'rows: 100' on tool 'analyze_tabular_file' selects number 100 alone" in problems[0].message
    assert "not a count" in problems[0].message and "'0-99'" in problems[0].message


def test_a_range_for_rows_passes(project):
    flow = ("---\nname: r\nsteps:\n  - id: read\n    type: tool\n    tool: analyze_tabular_file\n"
            "    inputs:\n      file_path: rechnungen.csv\n      rows: 0-99\n---\n")
    assert [p for p in check_text(flow, project) if p.severity == "error"] == []


def test_the_building_blocks_give_each_agents_context(project):
    from visual_agent_forge.backend.forge.tools.library.flow_tools import flow_building_blocks

    (project.agents_dir / "leser.md").write_text(
        "---\nname: leser\nmodel: m\ntools: [analyze_tabular_file]\noptions:\n  num_ctx: 16384\n---\nHi\n")
    assert "- leser (model m; 1 tool(s); context 16,384 tokens)" in run_tool(flow_building_blocks, project)


# The book summary of a real run (0 errors, but it did not run): the chapter's
# text read as a field of text, and a window of up to 10 chunks for a chapter
BOOK = '''---
name: summarize_large_document
inputs:
  - name: file_path
    type: text
steps:
  - id: outline
    type: tool
    tool: knowledge_file_outline
    inputs:
      file_path: "{{ inputs.file_path }}"
  - id: chapter_loop
    type: loop
    over: "{{ steps.outline.sections }}"
    item_var: section
    steps:
      - id: fetch_section
        type: tool
        tool: knowledge_fetch_context_window
        inputs:
          chunk_id: "{{ section.first_chunk }}"
          before: 0
          after: "{{ section.last_chunk - section.first_chunk }}"
      - id: read
        type: tool
        tool: knowledge_fetch_chunks
        inputs:
          first_chunk: "{{ section.first_chunk }}"
          last_chunk: "{{ section.last_chunk }}"
      - id: merge
        type: tool
        tool: merge_texts
        inputs:
          parts: ["{{ steps.fetch_section.text }}", "{{ steps.read }}", "{{ section.titel }}"]
---
'''


def test_the_text_of_a_knowledge_tool_has_no_fields(project):
    messages = [(p.severity, p.message) for p in check_text(BOOK, project)]
    assert ("error", "'steps.fetch_section.text': tool 'knowledge_fetch_context_window' gives text, without "
            "fields; use '{{ steps.fetch_section }}' itself.") in messages
    # The outline's sections are records: a wrong field of one is named
    assert any("titel" in text and "header, first_chunk, last_chunk, chunk_count" in text for _, text in messages)
    assert not any("steps.read" in text for _, text in messages)


def test_the_building_blocks_say_a_knowledge_read_is_text(project):
    from visual_agent_forge.backend.forge.tools.library.flow_tools import flow_building_blocks

    text = run_tool(flow_building_blocks, project)
    assert "knowledge_fetch_chunks(first_chunk*, last_chunk*)" in text and "-> text: the chunks in order" in text
    assert "sections: [{header, first_chunk, last_chunk, chunk_count}]" in text


MAILS = '''---
name: m
steps:
  - id: mails
    type: tool
    tool: imap_read_emails
    inputs:
      search_criteria: UNSEEN{extra}
  - id: each
    type: loop
    over: "{{{{ steps.mails.emails }}}}"
    item_var: email
    steps:
      - id: show
        type: tool
        tool: merge_texts
        inputs:
          parts: ["{{{{ email.subject }}}}", "{{{{ email.body }}}}"]
---
'''


@pytest.mark.parametrize("extra, error", [("", True), ("\n      include_body: false", True),
                                          ("\n      include_body: true", False),
                                          ('\n      include_body: "{{ inputs.full }}"', False)])
def test_a_field_only_with_an_argument_needs_it(project, extra, error):
    messages = [p.message for p in check_text(MAILS.format(extra=extra), project) if p.severity == "error"
                and "body" in p.message]
    if not error:
        assert messages == []
        return
    assert len(messages) == 1
    assert "have no field 'body'" in messages[0] and "body" not in messages[0].split("fields: ")[1].split(")")[0]
    assert messages[0].endswith("'body' comes only with 'include_body: true' on the tool step.")


def test_a_file_named_like_one_the_project_has_replaces_it(project):
    """Build a flow changes the agents and tasks a flow uses (an agent's
    think: false belongs in its file): a draft's file of an existing name
    replaces the project's, with a warning that says which file."""
    task = "---\nname: satz_bewerten\ninput_variables: [text]\n---\nBewerte {{ text }}\n"
    agent = "---\nname: Zeugnis Pruefer\nmodel: m\noptions:\n  think: false\n---\nHi\n"
    flow = ("---\nname: f\nsteps:\n  - id: a\n    type: agent\n    agent_id: zeugnis_pruefer\n"
            "    task_id: satz_bewerten\n    inputs:\n      text: x\n---\n")
    answer = f"````markdown\n{flow}````\n\n```markdown\n{task}```\n\n```markdown\n{agent}```\n"
    data = run_tool(check_flow_draft, project, json_output=True, flow_text=answer).data
    assert data["errors"] == 0 and data["warnings"] == 2
    assert "The draft's task file replaces tasks/satz_bewerten.md when it is taken over" in data["report"]
    assert "The draft's agent file replaces agents/zeugnis_pruefer.md" in data["report"]


def test_an_agent_built_into_vaf_is_not_a_flows_to_change(project):
    agent = "---\nname: vaf_builder\nmodel: m\n---\nHi\n"
    flow = "---\nname: f\nsteps:\n  - id: a\n    type: agent\n    agent_id: vaf_builder\n    task_id: t\n---\n"
    answer = f"````markdown\n{flow}````\n\n```markdown\n{agent}```\n"
    data = run_tool(check_flow_draft, project, json_output=True, flow_text=answer).data
    assert "'vaf_builder' is an agent built into VAF: a flow does not change it." in data["report"]


def test_building_blocks_bring_the_files_of_the_flow_to_change(project):
    """To change an agent or task the builder needs its file; only the
    project's own (a built-in one is VAF's)."""
    from visual_agent_forge.backend.forge.tools.library.flow_tools import flow_building_blocks

    flow = ("---\nname: f\nsteps:\n  - id: l\n    type: loop\n    over: [1]\n    steps:\n"
            "      - id: a\n        type: agent\n        agent_id: zeugnis_pruefer\n        task_id: satz_bewerten\n"
            "  - id: b\n    type: agent\n    agent_id: vaf_builder\n    task_id: vaf_draft_flow\n---\n")
    blocks = run_tool(flow_building_blocks, project, current_flow=flow)
    assert "Files of the agents and tasks the flow to change uses" in blocks
    # Nested in a loop too
    assert "agents/zeugnis_pruefer.md (only this flow uses it):\n````markdown\n---\nname: zeugnis_pruefer" in blocks
    assert "tasks/satz_bewerten.md (only this flow uses it):" in blocks
    assert "vaf_builder.md:" not in blocks and "vaf_draft_flow.md:" not in blocks
    assert "Files of the agents" not in run_tool(flow_building_blocks, project)


def test_a_python_block_inside_a_flow_in_three_backticks(project):
    """gemma4:12b's Collect sources: the flow in ```markdown, its ```python
    block inside, the task in the next ```markdown block, the flow block
    never closed. The python block's fence is not the flow's end: before,
    the flow lost its script (and the trial ran a sample for it)."""
    from visual_agent_forge.backend.services.flows.flow_draft import draft_parts

    flow = ("---\nname: f\nsteps:\n  - id: s\n    type: script\n    script: double\n    execution_mode: python\n"
            "    inputs:\n      n: 2\n---\n")
    task = "---\nname: t\ninput_variables: [x]\n---\nDo {{ x }}\n"
    answer = (f"Here it is.\n\n```markdown\n{flow}\n```python\ndef double(n):\n    return n * 2\n```\n\n"
              f"```markdown\n{task}```\n")
    parts = draft_parts(answer)
    assert parts.flow.rstrip().endswith("return n * 2\n```") and [t.strip() for t in parts.tasks] == [task.strip()]
    loaded = FlowLoaderService().load_flow_from_text(parts.flow, "f")
    assert list(loaded.inline_scripts) == ["double"]


def test_a_python_script_without_its_function_is_an_error(project):
    flow = ("---\nname: f\nsteps:\n  - id: s\n    type: script\n    script: double\n    execution_mode: python\n"
            "    inputs:\n      n: 2\n---\n\n```python\ndef double(n):\n    return n * 2\n")  # never closed
    messages = [p.message for p in check_text(flow, project) if p.severity == "error"]
    assert messages == ["There is no Python function 'double': no ```python block of the flow defines it (a block "
                        "needs its closing ```), and there is no scripts/double.py."]
    (Path(project.path) / "scripts").mkdir(exist_ok=True)
    (Path(project.path) / "scripts" / "double.py").write_text("def double(n):\n    return n * 2\n")
    assert [p for p in check_text(flow, project) if p.severity == "error"] == []


# gemma4:26b's Collect sources: on_error on the tool step instead of its loop
# (two corrections did not move it), and loop results read as '.items'
SOURCES = '''---
name: collect
inputs:
  - name: queries
    type: list
steps:
  - id: search_loop
    type: loop
    over: "{{ inputs.queries }}"
    item_var: query
    steps:
      - id: websearch
        type: tool
        tool: websearch
        inputs:
          query: "{{ query }}"
  - id: scrape_loop
    type: loop
    over: "{{ steps.search_loop.items }}"
    item_var: url
    steps:
      - id: scrape
        type: tool
        tool: scrape_website
        inputs:
          url: "{{ url }}"
        on_error: collect
---
'''


def test_a_misplaced_field_does_not_hide_the_rest(project):
    messages = [(p.step_id, p.message) for p in check_text(SOURCES, project) if p.severity == "error"]
    assert any(m.startswith("Step 'scrape': on_error is only available for loop steps. It belongs to the loop "
                            "'scrape_loop' around this step: move it there (on_error: collect)") for _, m in messages)
    # Checked in the same round: the loop's result has no field 'items'
    assert any("'steps.search_loop.items'" in m and "is a list" in m for _, m in messages), messages
    outside = SOURCES.replace("    over: \"{{ steps.search_loop.items }}\"", "    over: \"{{ steps.search_loop }}\"")
    outside = outside.replace("        on_error: collect\n", "").replace(
        "    item_var: query\n", "    item_var: query\n    on_error: collect\n")
    assert [p for p in check_text(outside, project) if p.severity == "error"] == []
    alone = "---\nname: a\nsteps:\n  - id: s\n    type: tool\n    tool: get_current_datetime\n    on_error: collect\n---\n"
    assert [p.message for p in check_text(alone, project)] == [
        "Step 's': on_error is only available for loop steps. Only a loop can go on past a failed item; "
        "a failing step outside a loop stops the run."]


# gemma4:26b's Collect sources after three rounds (2026-11-01): a Markdown
# table in the review message cut the frontmatter at its '| --- |', so the
# steps after it (knowledge_add) became documentation, unseen by the check
TABLE = '''---
name: collect
inputs:
  - name: folder
    type: text
    default: quellen
steps:
  - id: evaluate_loop
    type: loop
    over: ["https://a.example"]
    item_var: url
    steps:
      - id: evaluate
        type: tool
        tool: get_current_datetime
  - id: user_review
    type: hitl
    message: |
      | Title | URL |
      | --- | --- |
      {% for item in steps.evaluate_loop.items %}
      | {{ item.title }} | {{ item.url }} |
      {% endfor %}
    form:
      - name: keep
        type: list
  - id: add
    type: loop
    over: "{{ steps.user_review.keep }}"
    item_var: url
    steps:
      - id: add_one
        type: tool
        tool: knowledge_add
        approve: true
        inputs:
          source: "{{ url }}"
          folder: "{{ inputs.folder }}"
---
'''


def test_a_table_in_a_message_does_not_end_the_frontmatter(project):
    from visual_agent_forge.backend.services.flows.flow_draft import draft_parts, outline

    loaded = FlowLoaderService().load_flow_from_text(TABLE, "c")
    assert [s.id for s in loaded.steps] == ["evaluate_loop", "user_review", "add"]
    messages = [p.message for p in check_text(TABLE, project)]
    assert not any("declared but no step uses it" in m for m in messages)
    assert any("'steps.evaluate_loop.items'" in m and "is a list" in m for m in messages), messages
    assert draft_parts(f"````markdown\n{TABLE}````\n").flow.startswith("---\nname: collect")
    assert outline(TABLE, project)[-1] == "  - `add_one`: tool `knowledge_add`, no model, runs without asking (approve: true)"


def test_an_agent_prompt_with_placeholders_is_a_hint(project):
    """gemma4:26b wrote the task's {{ topic }} into the agent's prompt."""
    agent = "---\nname: evaluator\nmodel: m\n---\nYou judge sources.\nTopic: {{ topic }}\nText: {{ text }}\n"
    flow = ("---\nname: f\nsteps:\n  - id: a\n    type: agent\n    agent_id: evaluator\n    task_id: satz_bewerten\n"
            "    inputs:\n      satz: x\n      bereich: y\n---\n")
    hints = [p.message for p in check_text(flow, project, agent_files=[agent]) if p.severity == "warning"]
    assert any(m.startswith("The prompt of the agent 'evaluator' has {{ text }}, {{ topic }}: an agent's prompt is "
                            "not filled with values") for m in hints), hints


# gemma4:12b's Collect sources: the review's table read '.evaluate' of each
# result of the evaluation loop; each item is the task's answer itself
EVAL = '''---
name: e
steps:
  - id: rate
    type: loop
    over: ["a", "b"]
    item_var: text
    steps:
      - id: evaluate
        type: agent
        agent_id: zeugnis_pruefer
        task_id: judge
        inputs:
          text: "{{ text }}"
  - id: review
    type: hitl
    message: |
      {% for res in steps.rate -%}
      | {{ res.evaluate.title }} | {{ res.url }} |
      {% endfor %}
  - id: again
    type: loop
    over: "{{ steps.rate }}"
    item_var: row
    steps:
      - id: show
        type: tool
        tool: merge_texts
        inputs:
          parts: ["{{ row.title }}", "{{ row.useful }}", "{{ row.titel }}"]
---
'''


def test_the_items_of_a_loops_results_have_the_tasks_fields(project):
    (project.tasks_dir / "judge.md").write_text(
        "---\nname: judge\ninput_variables: [text]\noutput_format: json\noutput_schema:\n  type: object\n"
        "  properties:\n    useful: {type: boolean}\n    title: {type: string}\n    url: {type: string}\n---\nJudge {{ text }}\n")
    messages = [p.message for p in check_text(EVAL, project) if p.severity == "error"]
    assert any(m.startswith("'res.evaluate': the items of steps.rate have no field 'evaluate' (fields: useful, "
                            "title, url)") for m in messages), messages
    assert any(m.startswith("'row.titel': the items of {{ steps.rate }} have no field 'titel'") for m in messages)
    assert not any("res.url" in m or "row.title'" in m or "row.useful" in m for m in messages)


def test_a_flow_without_its_closing_frontmatter_line_is_repaired(project):
    """gemma4:26b's last correction of Collect sources left out the '---'
    after the last step: the whole answer was taken as the flow, and the
    check said 'expected a single document in the stream'."""
    flow = ("---\nname: f\nsteps:\n  - id: s\n    type: script\n    script: double\n    execution_mode: python\n"
            "    inputs:\n      n: 2\n\n```python\ndef double(n):\n    return n * 2\n```\n")
    answer = f"I have fixed the errors.\n\n````markdown\n{flow}````\n"
    data = run_tool(check_flow_draft, project, json_output=True, flow_text=answer).data
    assert data["errors"] == 0, data["report"]
    assert "had no closing '---' line after its last step; added it" in data["report"]
    assert data["flow"].startswith("---\nname: f") and "      n: 2\n---\n" in data["flow"]
    assert data["outline"] == ["- `s`: script `double`, no model"]
    # In a chat it stays the model's to fix, with a message that says what is missing
    text = run_tool(check_flow_draft, project, flow_text=answer)
    assert "needs a line '---' before and after it" in text and "single document" not in text


def test_a_frontmatter_closed_before_the_steps_is_repaired(project):
    """gpt-oss:20b (think high) closed the frontmatter after `inputs`, the
    steps below it, then a ```python block and a Markdown rule: the block
    was no flow, and three rounds got YAML errors about the answer's prose."""
    flow = ("---\nname: f\ninputs:\n  - name: n\n    type: number\n---\nsteps:\n  - id: s\n    type: script\n"
            "    script: double\n    execution_mode: python\n    inputs:\n      n: \"{{ inputs.n }}\"\n"
            "```python\ndef double(n):\n    return n * 2\n```\n\n---\n\n**Task – none**")
    answer = f"**Flow – `flows/f.md`**\n\n```markdown\n{flow}\n```\n"
    data = run_tool(check_flow_draft, project, json_output=True, flow_text=answer).data
    assert data["errors"] == 0, data["report"]
    assert "ended before its steps" in data["report"]
    assert data["flow"].startswith("---\nname: f\ninputs:") and "      n: \"{{ inputs.n }}\"\n---\n```python" in data["flow"]
    assert data["outline"] == ["- `s`: script `double`, no model"]


def test_a_field_of_a_list_or_text_is_repaired_in_build_a_flow(project):
    """gemma4:26b kept 'steps.get_paths.results' through two corrections,
    and read '.results' of a script that returns text: the fix is always
    the step itself, done with a hint."""
    flow = '''---
name: s
steps:
  - id: get_paths
    type: script
    script: get_paths
    inputs:
      files: [a, b]
  - id: each
    type: loop
    over: "{{ steps.get_paths.results }}"
    item_var: doc
    steps:
      - id: echo
        type: tool
        tool: merge_texts
        inputs:
          parts: ["{{ doc }}"]
  - id: joined
    type: script
    script: join_all
    inputs:
      parts: "{{ steps.each }}"
  - id: show
    type: tool
    tool: merge_texts
    inputs:
      parts: ["{{ steps.joined.results }}", "{{ steps.get_paths.results | length }}"]
---

```python
def get_paths(files):
    return [f for f in files]


def join_all(parts):
    return "\\n".join(str(p) for p in parts)
```
'''
    # In the editor and the chat: errors, the text script's field among them
    errors = [p.message for p in check_text(flow, project) if p.severity == "error"]
    assert any("'steps.joined.results': script 'join_all' gives text, without fields" in m for m in errors), errors
    data = run_tool(check_flow_draft, project, json_output=True, flow_text=f"````markdown\n{flow}````\n").data
    assert data["errors"] == 0, data["report"]
    assert "'steps.get_paths.results' became '{{ steps.get_paths }}'" in data["report"]
    assert "'steps.joined.results' became '{{ steps.joined }}'" in data["report"]
    assert '"{{ steps.get_paths }}"' in data["flow"] and "{{ steps.get_paths | length }}" in data["flow"]
    assert ".results" not in data["answer"]


OTHER_FLOW = ("---\nname: Other\nsteps:\n  - id: a\n    type: agent\n    agent_id: zeugnis_pruefer\n"
              "    task_id: satz_bewerten\n---\n")


def test_a_file_another_flow_uses_is_changed_in_a_copy(project):
    """Rather two files than a broken flow: the person merges them later,
    after comparing; not a model's call."""
    from visual_agent_forge.backend.forge.tools.library.flow_tools import flow_building_blocks

    (project.flows_dir).mkdir(parents=True, exist_ok=True)
    (project.flows_dir / "other.md").write_text(OTHER_FLOW, encoding="utf-8")
    (project.tasks_dir / "satz_bewerten_v2.md").write_text("---\nname: satz_bewerten_v2\n---\nAlt\n")
    flow = ("---\nname: Mine\nsteps:\n  - id: a\n    type: agent\n    agent_id: zeugnis_pruefer\n"
            "    task_id: satz_bewerten\n---\n")
    blocks = run_tool(flow_building_blocks, project, current_flow=flow)
    # The next free number: _v2 is taken
    assert "tasks/satz_bewerten.md (also used by flow other: a change goes into a copy named satz_bewerten_v3)" in blocks

    task = "---\nname: satz_bewerten\ninput_variables: [text]\n---\nBewerte {{ text }}\n"
    answer = f"````markdown\n{flow}````\n\n```markdown\n{task}```\n"
    data = run_tool(check_flow_draft, project, json_output=True, flow_text=answer).data
    assert ("tasks/satz_bewerten.md is also used by flow 'other': changing it would change that flow too. "
            "Give the changed task a name of its own, 'satz_bewerten_v3'") in data["report"]


def test_the_flow_being_changed_is_not_another_flow(project):
    (project.flows_dir).mkdir(parents=True, exist_ok=True)
    (project.flows_dir / "other.md").write_text(OTHER_FLOW, encoding="utf-8")
    task = "---\nname: satz_bewerten\ninput_variables: [text]\n---\nBewerte {{ text }}\n"
    answer = f"````markdown\n{OTHER_FLOW}````\n\n```markdown\n{task}```\n"
    data = run_tool(check_flow_draft, project, json_output=True, flow_text=answer).data
    assert "also used by" not in data["report"] and "replaces tasks/satz_bewerten.md" in data["report"]


def test_a_step_list_without_its_key_and_without_a_flow_block(project):
    """gpt-oss:20b closed the frontmatter after `inputs` and wrote the step
    list without `steps:`; an answer whose blocks hold no flow at all said
    'found character `' about its first line."""
    flow = ("---\nname: f\n---\n- id: s\n  type: script\n  script: double\n  execution_mode: python\n"
            "  inputs:\n    n: 2\n```python\ndef double(n):\n    return n * 2\n```\n")
    data = run_tool(check_flow_draft, project, json_output=True, flow_text=f"```markdown\n{flow}```\n").data
    assert data["errors"] == 0, data["report"]
    assert "with the key 'steps:' above the list" in data["report"]
    assert data["outline"] == ["- `s`: script `double`, no model"]
    none = run_tool(check_flow_draft, project, json_output=True,
                    flow_text="Here:\n\n```markdown\n---\nname: f\n---\nText.\n```\n").data
    assert "The answer has no flow file" in none["report"] and "found character" not in none["report"]


def test_an_answer_cut_off_inside_its_flow_block_says_so(project):
    """qwen3.8 thought 14k tokens into a full 32k context: the flow block
    broke off in the frontmatter ('... in einen neuen Abschnitt zer'), and
    the check said only 'no flow file'."""
    cut = ("So umgebaut:\n\n`````markdown\n---\nname: f\ninputs:\n  - name: max_words\n"
           "    description: \"Wann das Transkript in einen neuen Abschnitt zer")
    data = run_tool(check_flow_draft, project, json_output=True, flow_text=cut).data
    assert data["errors"] == 1 and "was cut off instead" in data["report"] and "num_ctx" in data["report"]
    # A closed block without a flow is still 'no flow file'
    closed = run_tool(check_flow_draft, project, json_output=True, flow_text=cut + "\n`````\n").data
    assert "The answer has no flow file" in closed["report"]


def test_a_block_closed_with_another_fence_names_the_fence(project):
    """qwen4 opened a block with six backticks and closed it with four at a
    third of its context (2026-12-04): 'most likely the context was full'
    sent it the wrong way. The message names the fence it opened with and
    puts the mismatch first."""
    answer = ("Hier:\n\n``````text\nDer Flow:\n````markdown\n---\nname: f\nsteps:\n  - id: s\n"
              "    type: script\n    script: double\n---\n```python\ndef double():\n    return 2\n```\n"
              "````\n")
    data = run_tool(check_flow_draft, project, json_output=True, flow_text=answer).data
    assert "The answer ends inside a code block opened with ``````: no line closes it with that same " \
           "fence. Close each block with the fence it opened with" in data["report"]


def test_a_new_agent_the_draft_does_not_bring_is_named(project):
    text = "---\nname: f\nsteps:\n  - id: a\n    type: agent\n    agent_id: reminder_writer\n    task_id: x\n---\n"
    data = run_tool(check_flow_draft, project, json_output=True, flow_text=text).data
    assert "A new agent: write it as an agent file of its own." in data["report"]


def test_an_empty_answer_says_so(project):
    """gpt-oss:20b (think high) filled the context with its thinking and
    answered nothing, twice: the check said 'steps: Field required'."""
    data = run_tool(check_flow_draft, project, json_output=True, flow_text="").data
    assert data["errors"] == 1 and "The answer is empty" in data["report"] and "num_ctx" in data["report"]
    assert "Field required" not in data["report"]


@pytest.mark.parametrize("note", [context_full_text(65536), empty_answer_text(12)])
def test_a_note_in_place_of_an_answer_says_so(project, note):
    """flint-1.1 filled its 64K context with thinking in three rounds: the
    check read the note '(No answer: the context was full ...)' as YAML and
    said 'mapping values are not allowed here', twice."""
    data = run_tool(check_flow_draft, project, json_output=True, flow_text=note).data
    assert data["errors"] == 1
    assert "There is no flow to check: (No answer:" in data["report"]
    assert "mapping values" not in data["report"]


def test_an_answer_with_only_the_changed_task_keeps_the_flow(project):
    """"Change only this task": qwen3.8 answered with the task alone, and
    the check asked for a flow file and took the flow it was changing (file
    minutes.md, name besprechung_aufgaben) for another flow using the task.
    With the flow being changed, the task replaces the project's file."""
    project.flows_dir.mkdir(parents=True, exist_ok=True)
    flow = ("---\nname: besprechung_aufgaben\nsteps:\n  - id: a\n    type: agent\n    agent_id: zeugnis_pruefer\n"
            "    task_id: satz_bewerten\n    inputs:\n      satz: x\n      bereich: y\n---\n")
    (project.flows_dir / "minutes.md").write_text(flow, encoding="utf-8")
    task = "---\nname: satz_bewerten\ninput_variables: [satz, bereich]\n---\nBewerte genauer: {{ satz }} ({{ bereich }})\n"
    answer = f"Only the task changes.\n\n```markdown\n{task}```\n"
    data = run_tool(check_flow_draft, project, json_output=True, flow_text=answer, current_flow=flow).data
    assert data["errors"] == 0, data["report"]
    assert "replaces tasks/satz_bewerten.md when it is taken over" in data["report"]
    assert data["flow"] == flow and data["task_files"] == [task]
    # Without the flow being changed it stays an answer without a flow
    alone = run_tool(check_flow_draft, project, json_output=True, flow_text=answer).data
    assert "The answer has no flow file" in alone["report"]


def test_a_correction_with_only_a_task_keeps_the_rounds_flow(project):
    """inkling-2-small's last correction (2026-12-10) sent only the task it
    fixed: the check completed it with the flow the build started from, so
    its new planner flow was lost, and the review judged the old one. The
    round before's flow and other files stay; the task replaces its own."""
    old_flow = "---\nname: builder\nsteps:\n  - id: a\n    type: agent\n    agent_id: zeugnis_pruefer\n    task_id: satz_bewerten\n    inputs:\n      satz: x\n      bereich: y\n---\n"
    new_flow = ("---\nname: builder\nsteps:\n  - id: plan\n    type: agent\n    agent_id: planner\n    task_id: make_plan\n"
                "    inputs:\n      request: x\n  - id: join\n    type: script\n    script: join\n    execution_mode: python\n"
                "    inputs:\n      plan: \"{{ steps.plan }}\"\n---\n```python\ndef join(plan):\n    return plan\n```\n")
    agent = "---\nname: planner\nmodel: default\n---\nYou plan.\n"
    broken = "---\nname: make_plan\ninput_variables: [request]\n---\nPlan {{ request }} like {{ inputs.name }}.\n"
    fixed = "---\nname: make_plan\ninput_variables: [request]\n---\nPlan {{ request }}.\n"
    round_before = (f"The new builder.\n\n`````markdown\n{new_flow}`````\n\n````markdown\n{agent}````\n\n"
                    f"````markdown\n{broken}````\n")
    answer = f"Only the task changes.\n\n````markdown\n{fixed}````\n"
    data = run_tool(check_flow_draft, project, json_output=True, flow_text=answer, current_flow=old_flow,
                    previous_answer=round_before).data
    assert data["errors"] == 0, data["report"]
    assert data["flow"].strip() == new_flow.strip()  # not the flow the build started from
    assert [t.strip() for t in data["task_files"]] == [fixed.strip()]  # the fixed task, not the broken one
    assert [a.strip() for a in data["agent_files"]] == [agent.strip()]  # kept from the round before
    assert "checked with the flow and the other files of the round before" in data["report"]
    # The answer handed on (to the next round, to Take over all) holds all of it
    assert "def join(plan)" in data["answer"] and "You plan." in data["answer"]
    # An answer with its flow is taken as it is
    whole = run_tool(check_flow_draft, project, json_output=True, flow_text=round_before,
                     previous_answer=round_before).data
    assert "round before" not in whole["report"]


def test_an_agent_file_no_step_uses_is_named(project):
    """The merging step got data_merger, the agent task_reconciler written
    for it stayed unused; Take over all would have saved it."""
    flow = "---\nname: f\nsteps:\n  - id: a\n    type: agent\n    agent_id: zeugnis_pruefer\n    task_id: x\n---\n"
    agent = "---\nname: task_reconciler\nmodel: default\n---\nYou merge.\n"
    messages = [p.message for p in check_text(flow, project, new_tasks={"x"}, agent_files=[agent])]
    assert any("brings the agent file 'task_reconciler', but no step uses it" in m for m in messages)
    used = flow.replace("zeugnis_pruefer", "task_reconciler")
    assert not any("no step uses it" in p.message for p in check_text(used, project, new_tasks={"x"}, agent_files=[agent]))


def test_an_input_with_an_empty_default_must_be_optional(project):
    """The meeting flow's date 'can stay empty' had default: "" without
    required: false: the start form refused it, the trial did not start."""
    flow = ("---\nname: f\ninputs:\n  - name: day\n    type: text\n    default: \"\"\nsteps:\n"
            "  - id: s\n    type: script\n    script: noop\n    execution_mode: python\n    inputs:\n"
            "      d: \"{{ inputs.day }}\"\n---\n```python\ndef noop(d):\n    return d\n```\n")
    messages = [p.message for p in check_text(flow, project) if p.severity == "error"]
    assert any("has the empty default" in m and "required: false" in m for m in messages)
    optional = flow.replace('default: ""', 'default: ""\n    required: false')
    assert not [p for p in check_text(optional, project) if p.severity == "error"]


def test_loop_item_names_the_loop_s_item_var(tmp_path):
    """Other flow tools write the current item as `loop.item`; VAF names it
    by item_var. The check says so before any trial, and a run's error
    too (a model kept writing loop.item.url through three corrections)."""
    from visual_agent_forge.backend.services.flows.input_resolver_service import (
        InputResolverService,
        TemplateResolveError,
    )

    project = make_project(tmp_path)
    text = (
        "---\nname: f\ninputs:\n  - name: urls\n    type: list\nsteps:\n"
        "  - id: scrape\n    type: loop\n    over: \"{{ inputs.urls }}\"\n    item_var: candidate\n    steps:\n"
        "      - id: one\n        type: tool\n        tool: scrape_website\n"
        "        inputs:\n          url: \"{{ loop.item.url }}\"\n          max_chars: \"{{ 1000 * loop.index }}\"\n"
        "  - id: listed\n    type: loop\n    over: \"{{ inputs.urls }}\"\n    steps:\n"
        "      - id: two\n        type: tool\n        tool: scrape_website\n"
        "        inputs:\n          url: \"{% for x in [item] %}{{ x }}{% if loop.first %}{% endif %}{% endfor %}\"\n"
        "---\n")
    messages = [p.message for p in check_text(text, project)]
    assert any("'loop.item' does not exist: the current item is '{{ candidate }}'" in m for m in messages)
    assert not any(m.startswith("'loop.index'") for m in messages)  # a real counter
    assert not any("loop.first" in m for m in messages)  # Jinja's own loop inside {% for %}

    with pytest.raises(TemplateResolveError, match="item_var gives"):
        InputResolverService().evaluate("{{ loop.item.url }}", {"loop": {"index": 1}, "candidate": {"url": "u"}})


def test_a_task_input_its_prompt_does_not_use_is_an_error(tmp_path):
    """A builder declared text, topic and url and wrote "You receive a
    source text" without {{ text }}: the model would rate pages unseen."""
    project = make_project(tmp_path)
    flow = ("---\nname: f\ninputs:\n  - name: page\n    type: text\nsteps:\n"
            "  - id: rate\n    type: agent\n    agent_id: vaf_default\n    task_id: rate_page\n"
            "    inputs:\n      text: \"{{ inputs.page }}\"\n      topic: x\n---\n")
    task = ("---\nname: rate_page\ninput_variables: [text, topic]\noutput_format: text\n---\n"
            "Rate the source text you receive for the topic {{ topic }}.\n")
    messages = [p.message for p in check_text(flow, project, new_tasks={"rate_page"}, task_files=[task])]
    assert any("declares input 'text' but its prompt does not use it" in m and "'{{ text }}'" in m for m in messages)
    assert not any("input 'topic' but" in m for m in messages)


@pytest.mark.parametrize("task_id", ["vaf_draft_flow", "vaf_correct_flow"])
def test_only_a_changed_flow_may_be_left_out_of_the_answer(task_id):
    """'Just those files, the flow stays as it is' holds for a flow the
    request changes; for a new flow there is none to stay (inkling-2-mini
    answered a correction with the agent alone, 2026-11-26)."""
    from visual_agent_forge.backend.core import task_loader
    from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import render_task_prompt

    task = task_loader.load_from_file(task_loader.BUILTIN_TASKS_DIR / f"{task_id}.md")
    values = {name: "" for name in task.input_variables} | {"request": "r", "draft": "d", "problems": "p"}
    new = render_task_prompt(task, values)
    changed = render_task_prompt(task, values | {"current_flow": "---\nname: F\nsteps: []\n---\n"})
    assert "This is a new flow" in new and "the flow stays as it is" not in new
    assert "the flow stays as it is" in changed and "This is a new flow" not in changed


def test_build_a_flow_writes_with_an_agent_that_does_not_check_itself():
    """Build a flow lists the building blocks before the draft and checks
    every answer after it. vaf_builder's own prompt told it to do both
    itself, the task said not to; qwen3.8:27b followed the agent and
    checked its draft three times, filling 97 % of its context
    (2026-11-27). The flow's writer has no such tools."""
    from visual_agent_forge.backend.core import agent_loader
    from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderService, builtin_flow_files

    flow = FlowLoaderService().load_flow_from_text(builtin_flow_files()["vaf_build_flow"].read_text(encoding="utf-8"),
                                                   "vaf_build_flow")

    def agents(steps):
        for step in steps:
            if step.agent_id:
                yield step.id, step.agent_id
            for nested in (step.steps, step.then_steps, step.else_steps):
                yield from agents(nested or [])

    used = dict(agents(flow.steps))
    assert {used[s] for s in ("draft", "correction_1", "correction_2")} == {"vaf_flow_writer"}, used
    writer = agent_loader.load_from_file(agent_loader.BUILTIN_AGENTS_DIR / "vaf_flow_writer.md")
    assert not {"check_flow_draft", "flow_building_blocks"} & set(writer.tools)
    assert "check_flow_draft" not in writer.system_prompt
    builder = agent_loader.load_from_file(agent_loader.BUILTIN_AGENTS_DIR / "vaf_builder.md")
    assert writer.model == builder.model and writer.options.num_ctx == builder.options.num_ctx


def test_a_frontmatter_marked_with_four_dashes_is_repaired(project):
    """qwen4 opened its flow with '----' in its last round (2026-12-04): no
    frontmatter, 'no flow file', and the build was lost. Now the lines are
    made '---' with a warning; a rule of dashes in the body stays."""
    flow = ("----\nname: f\nsteps:\n  - id: s\n    type: script\n    script: double\n    execution_mode: python\n"
            "----\n\nSome notes\n\n----\n\n```python\ndef double():\n    return 2\n```\n")
    data = run_tool(check_flow_draft, project, json_output=True, flow_text=f"````markdown\n{flow}````\n").data
    assert data["errors"] == 0, data["report"]
    assert "was marked with more than three dashes; made it '---'" in data["report"]
    from visual_agent_forge.backend.services.flows.flow_draft import repair_draft

    fixed, _ = repair_draft(f"````markdown\n{flow}````\n")
    assert "\n---\nname: f\n" in fixed and "Some notes\n\n----\n" in fixed


def test_a_syntax_error_in_python_does_not_hide_the_other_problems(project):
    """Build a flow's last correction (2026-12-11) saw only a broken
    f-string: the check stopped at the syntax error, and a step without
    `script:` stayed unreported, so the correction fixed one error and the
    other was left. Both come in one report now."""
    flow = (
        "---\nname: f\nsteps:\n"
        "  - id: split\n    type: script\n    script: split\n    execution_mode: python\n"
        "  - id: parse\n    type: script\n    execution_mode: python\n"
        "  - id: draft\n    type: agent\n    agent_id: no_such_agent\n    task_id: x\n"
        "---\n```python\ndef split():\n    return f\"{1}}\"\n\ndef parse():\n    return 1\n```\n"
    )
    messages = [p.message for p in check_text(flow, project, new_tasks={"x"})]
    assert any(m.startswith("Syntax error in inline script") for m in messages), messages
    assert any("requires 'script'" in m for m in messages), messages
    # The syntax error is reported once for the block, not once per function in it
    assert sum(m.startswith("Syntax error") for m in messages) == 1

    # Without the schema error the steps are checked too: the unknown agent shows
    fixed = flow.replace("  - id: parse\n    type: script\n    execution_mode: python\n",
                         "  - id: parse\n    type: script\n    script: parse\n    execution_mode: python\n")
    messages = [p.message for p in check_text(fixed, project, new_tasks={"x"})]
    assert any(m.startswith("Syntax error in inline script") for m in messages), messages
    assert any("no_such_agent" in m for m in messages), messages
