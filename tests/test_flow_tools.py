"""Agents start flows (start_flow), read their runs (get_flow_run), and the
chat session that started a run gets a note when it stops, which its next
turn hands to the model as system information."""

import asyncio
import json
import re
import threading
import time
from types import SimpleNamespace

import pytest

from flow_helpers import make_project
from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.forge.ollama_agent import agent_factory
from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import resolve_job
from visual_agent_forge.backend.forge.tools.library.flow_tools import get_flow_run, list_flows, start_flow
from visual_agent_forge.backend.models import SessionMessage
from visual_agent_forge.backend.services import job_service, session_notices
from visual_agent_forge.backend.services.flows.flow_run_manager import flow_run_manager
from visual_agent_forge.schemas.flow_runs import FlowInputRequest, FlowRunStatus

GREETING = '''---
name: Greeting
description: Greets someone.
inputs:
  - name: who
    type: text
    description: Whom to greet
  - name: times
    type: number
    default: 2
    required: false
steps:
  - id: greet
    type: script
    script: greet
    inputs:
      who: "{{ inputs.who }}"
      times: "{{ inputs.times }}"
---

```python #greet
def greet(who, times):
    return " ".join(["hello " + who] * times)
```
'''

REVIEWED = '''---
name: Reviewed greeting
steps:
  - id: review
    type: hitl
    message: "Greet Anna?"
    form:
      - name: decision
        type: choice
        options: [ok, stop]
  - id: greet
    type: script
    script: greet
    inputs: {}
---

```python #greet
def greet():
    return "hello Anna"
```
'''


@pytest.fixture
def project(tmp_path):
    project = make_project(tmp_path)
    project.flows_dir.mkdir(parents=True)
    (project.flows_dir / "greeting.md").write_text(GREETING, encoding="utf-8")
    (project.flows_dir / "reviewed.md").write_text(REVIEWED, encoding="utf-8")
    return project


@pytest.fixture
def loop():
    """The server's event loop, where flow runs live; the tools are called
    from this test's thread like from a job's worker thread."""
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()
    yield loop
    loop.call_soon_threadsafe(loop.stop)
    thread.join(5)


def on(loop, coro):
    return asyncio.run_coroutine_threadsafe(coro, loop).result(10)


def execution_id(text):
    return re.search(r"execution_id ([0-9a-f-]{36})", text).group(1)


def notes(project, session_id="chat"):
    with get_session_by_path(project.db_path) as db:
        taken = session_notices.take(db, session_id)
        db.commit()
    return taken


def wait_for(check, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(0.05)
    raise AssertionError("condition not reached")


def test_list_flows_names_the_inputs(project):
    text = list_flows(_project=project)
    # The ids in a head line: it survives when an older turn's result is outlined
    assert text.splitlines()[0].startswith("Flows (") and "greeting" in text.splitlines()[0]
    assert "- greeting: Greeting — Greets someone." in text
    assert "who (text; required): Whom to greet" in text and "times (number; optional, default 2)" in text


def test_started_run_reports_back_to_the_chat_session(project, loop):
    text = start_flow(_project=project, _session_id="chat", _event_loop=loop,
                      flow_id="greeting", inputs={"who": "Anna"})
    assert text.startswith("Started flow 'Greeting'")
    # Where the user finds it (models answered "beside the chat", where flows never show)
    assert "Flows in the left menu, the flow 'Greeting' in the Flow selector" in text
    assert "Not in the panel beside the chat" in text
    # An agent cannot write on its own (Trico promised to report back)
    assert "do not promise to report back" in text
    run_id = execution_id(text)
    run = wait_for(lambda: (r := on(loop, flow_run_manager.get(project, run_id))).status is FlowRunStatus.COMPLETED and r)
    assert run.session_id != "chat" and run.notify_session_id == "chat"  # its own session, the note for ours
    note = wait_for(lambda: notes(project))
    assert note == [f"Flow 'Greeting' (execution_id {run_id}) completed. Result: hello Anna hello Anna"]
    assert notes(project) == []  # delivered once
    assert "completed. Result: hello Anna" in get_flow_run(_project=project, _event_loop=loop, execution_id=run_id)


def test_a_long_result_and_a_steps_result_are_read_whole(project, loop):
    # To discuss what a flow found, the agent reads it all, not 1,500 characters
    run_id = execution_id(start_flow(_project=project, _session_id="chat", _event_loop=loop,
                                     flow_id="greeting", inputs={"who": "Anna", "times": 1000}))
    wait_for(lambda: on(loop, flow_run_manager.get(project, run_id)).status is FlowRunStatus.COMPLETED)
    whole = " ".join(["hello Anna"] * 1000)  # 10,999 characters

    report = get_flow_run(_project=project, _event_loop=loop, execution_id=run_id)
    # Its start and its end, with what lies between
    assert f"Result: {whole[:500]} … (9,499 characters left out: start=500 reads them) … {whole[-1000:]}" in report
    assert "Steps with results (get_flow_run with step='<id>'): greet;" in report
    # The note says so too: from the shortened start alone, Trico explained a dossier he had not read
    note = wait_for(lambda: notes(project))[-1]
    assert "start=500 reads them" in note and "step='<id>'" in note

    second = get_flow_run(_project=project, _event_loop=loop, execution_id=run_id, start=1500)
    assert second.startswith(whole[1500:7500])
    assert second.endswith("[characters 1,500–7,500 of 10,999; go on with get_flow_run(execution_id, start=7500)]")
    last = get_flow_run(_project=project, _event_loop=loop, execution_id=run_id, start=7500)
    assert last == whole[7500:] + "\n[characters 7,500–10,999 of 10,999, the end]"

    step = get_flow_run(_project=project, _event_loop=loop, execution_id=run_id, step="greet")
    # The first page of a long text brings its end along (a report's check)
    assert step.startswith(whole[:5000]) and "go on with get_flow_run(execution_id, step='greet', start=5000)" in step
    assert step.endswith(whole[-1000:].split(" ", 1)[1]) or step.endswith(whole[-1000:])
    wrong = get_flow_run(_project=project, _event_loop=loop, execution_id=run_id, step="draft")
    assert wrong == "Error: step 'draft' has no result in this run. Steps with results: greet."
    beyond = get_flow_run(_project=project, _event_loop=loop, execution_id=run_id, start=20000)
    assert beyond == "Nothing from character 20000 on: the result has 10,999 characters."


def test_pages_follow_the_agents_context(project, loop):
    run_id = execution_id(start_flow(_project=project, _session_id="chat", _event_loop=loop,
                                     flow_id="greeting", inputs={"who": "Anna", "times": 1000}))
    wait_for(lambda: on(loop, flow_run_manager.get(project, run_id)).status is FlowRunStatus.COMPLETED)
    # 8k context: about 7,000 characters per page instead of 6,000
    page = get_flow_run(_project=project, _event_loop=loop, execution_id=run_id, start=1500, _num_ctx=8192)
    assert "[characters 1,500–8,668 of 10,999; go on with get_flow_run(execution_id, start=8668)]" in page


def test_a_result_is_saved_as_a_file_without_reading_it(project, loop):
    run_id = execution_id(start_flow(_project=project, _session_id="chat", _event_loop=loop,
                                     flow_id="greeting", inputs={"who": "Anna", "times": 1000}))
    wait_for(lambda: on(loop, flow_run_manager.get(project, run_id)).status is FlowRunStatus.COMPLETED)
    whole = " ".join(["hello Anna"] * 1000)
    saved = get_flow_run(_project=project, _event_loop=loop, execution_id=run_id, save_as="book.md",
                         _session_id="chat")
    assert saved.startswith("Saved the result as workbench/chat/book.md (10,999 characters).")
    assert "hello Anna hello" not in saved  # the text itself does not go through the model
    assert (project.workbench_dir / "chat" / "book.md").read_text(encoding="utf-8") == whole
    step = get_flow_run(_project=project, _event_loop=loop, execution_id=run_id, step="greet",
                        save_as="greet.txt", _session_id="chat")
    assert "Saved step 'greet' as workbench/chat/greet.txt" in step
    with pytest.raises(ValueError, match="exists already"):
        get_flow_run(_project=project, _event_loop=loop, execution_id=run_id, save_as="book.md", _session_id="chat")
    with pytest.raises(ValueError, match="only text and data files"):
        get_flow_run(_project=project, _event_loop=loop, execution_id=run_id, save_as="book.pdf", _session_id="chat")


def test_review_note_is_replaced_by_the_newer_one(project, loop):
    run_id = execution_id(start_flow(_project=project, _session_id="chat", _event_loop=loop, flow_id="reviewed"))
    wait_for(lambda: on(loop, flow_run_manager.get(project, run_id)).status is FlowRunStatus.AWAITING_INPUT)
    wait_for(lambda: "waits for the user's review" in get_flow_run(_project=project, _event_loop=loop, execution_id=run_id))
    on(loop, flow_run_manager.submit_input(project, run_id, FlowInputRequest(path="review", values={"decision": "ok"})))
    wait_for(lambda: on(loop, flow_run_manager.get(project, run_id)).status is FlowRunStatus.COMPLETED)
    # Not delivered in between: only the news counts
    taken = wait_for(lambda: (n := notes(project)) and "completed" in n[-1] and n)
    assert len(taken) == 1 and "hello Anna" in taken[0]


def test_mistakes_come_back_to_the_model(project, loop):
    missing = start_flow(_project=project, _session_id="chat", _event_loop=loop, flow_id="greeting", inputs={})
    assert missing.startswith("Error:") and "who" in missing and "list_flows" in missing
    unknown = start_flow(_project=project, _session_id="chat", _event_loop=loop, flow_id="invoice")
    assert unknown == "Error: there is no flow 'invoice'. Flows: greeting, reviewed, vaf_build_flow."
    assert "no flow run 'nope'" in get_flow_run(_project=project, _event_loop=loop, execution_id="nope")


def test_an_agent_step_of_a_flow_cannot_start_flows(project, loop):
    with pytest.raises(PermissionError):
        start_flow(_project=project, _session_id="chat", _event_loop=loop, flow_id="greeting",
                   inputs={"who": "Anna"}, _flow_exec_id="run-1")


def test_without_a_server_loop_nothing_starts(project):
    with pytest.raises(RuntimeError, match="running VAF server"):
        start_flow(_project=project, _session_id="chat", _event_loop=None, flow_id="greeting", inputs={"who": "A"})


def test_tools_stay_out_of_flows():
    assert not any(tool.in_flows for tool in (list_flows, start_flow, get_flow_run))
    assert start_flow.requires_approval is True


class Recorder:
    messages: list = []

    def run_turn_stream(self, turn_index, messages):
        Recorder.messages = messages
        yield SimpleNamespace(thinking_delta=None, content_delta="Noted.", phase_type=None, phase_completed=None)
        return [{"role": "assistant", "content": "Noted."}], None


def test_next_turn_gets_the_note_as_system_information(project, monkeypatch):
    project.agents_dir.mkdir(parents=True)
    (project.agents_dir / "trico.md").write_text("---\nname: trico\nmodel: m\n---\nHi.\n")
    monkeypatch.setattr(agent_factory.AgentFactory, "create_from_file",
                        lambda self, agent_file_path, tool_context=None, **kw: Recorder())
    session_notices.add(project.db_path, "chat", "run-1", "Flow 'Greeting' (execution_id run-1) completed.")

    def turn(prompt):
        job = resolve_job(project=project, session_id="chat", agent_id="trico", prompt=prompt, isolated=False)
        asyncio.run(job_service.run_agent_worker(job))
        return Recorder.messages[-1]["content"]

    first = turn("How are you?")
    assert first.startswith("[System information, not written by the user]\n- Flow 'Greeting'")
    assert first.endswith("\n\nHow are you?")
    with get_session_by_path(project.db_path) as db:
        user = db.query(SessionMessage).filter(SessionMessage.role == "user").first()
        steps = json.loads(db.query(SessionMessage).filter(SessionMessage.role == "assistant").first().steps_json)
    assert user.content == "How are you?"  # the saved prompt stays the user's
    assert {"type": "notice", "status": "info", "content": "Flow 'Greeting' (execution_id run-1) completed."} in steps
    assert turn("And now?") == "And now?"  # delivered once


def test_notes_are_written_from_any_event_loop(project):
    """The manager outlives event loops (tests, the CLI): two notes written
    at once in one loop, then in another, all arrive, the newest kept. An
    asyncio.Lock bound to the first loop failed in the second, now and
    then (lost the note; seen on Windows CI)."""
    from visual_agent_forge.backend.services.flows.flow_run_manager import FlowRunManager

    manager = FlowRunManager()

    async def two_at_once(run_id):
        run = SimpleNamespace(execution_id=run_id, notify_session_id="chat")
        await asyncio.gather(manager._notify_session(project, run, 1, f"{run_id} waits"),
                             manager._notify_session(project, run, 2, f"{run_id} completed"))

    for run_id in ("run-a", "run-b"):
        asyncio.run(two_at_once(run_id))
        assert notes(project) == [f"{run_id} completed"]


def test_documents_are_files_the_run_made_not_its_sources():
    from visual_agent_forge.backend.services.flows import flow_report
    from visual_agent_forge.schemas.flow_runs import FlowRunState

    run = FlowRunState(execution_id="r", flow_id="f", session_id="s",
                       output="See workbench/flow-x/dossier.pdf",
                       results={"list_docs": {"files": [{"path": "knowledge/berufung/News.md"}]}})
    # A dossier's sources were listed as documents it made
    assert flow_report.documents(run) == ["workbench/flow-x/dossier.pdf"]


def test_find_reads_only_the_parts_holding_a_text(project, loop):
    from visual_agent_forge.backend.services.flows import flow_report

    sources = ("## 5ms.ch.md\n\n### In short\n\nSelf-reflection.\n\n"
               "## Berufung statt Burnout - Popping Consulting.md\n\n### In short\n\nWofür gehe ich wirklich los?\n\n"
               "## The Road not taken.md\n\nNothing new.")
    # One source's summary by its file name: the section under its heading, sub-sections included
    assert flow_report.find_parts(sources, "popping consulting") == (
        "## Berufung statt Burnout - Popping Consulting.md\n\n### In short\n\nWofür gehe ich wirklich los?")
    # A hit in a body: the section under the nearest heading above it
    assert flow_report.find_parts(sources, "nothing new") == "## The Road not taken.md\n\nNothing new."
    assert flow_report.find_parts(sources, "Traumdeutung") is None

    # Text without headings: the text around each hit; and through the tool
    run_id = execution_id(start_flow(_project=project, _session_id="chat", _event_loop=loop,
                                     flow_id="greeting", inputs={"who": "Anna", "times": 2}))
    wait_for(lambda: on(loop, flow_run_manager.get(project, run_id)).status is FlowRunStatus.COMPLETED)
    found = get_flow_run(_project=project, _event_loop=loop, execution_id=run_id, step="greet", find="anna")
    assert found == "hello Anna hello Anna"
    missing = get_flow_run(_project=project, _event_loop=loop, execution_id=run_id, find="Berta")
    assert missing == "'Berta' is not in the result nor in any step's result. Steps with results: greet."


def test_a_text_not_in_the_result_is_read_from_the_smallest_step_holding_it():
    """Trico looked for a source's URL by its title in a Collect sources
    run: ten calls answered "not in the result", one read 45,000
    characters of page texts. Now one call reads it from the step listing
    candidates and names the others."""
    from visual_agent_forge.backend.forge.tools.library.flow_tools import _find_in_steps
    from visual_agent_forge.backend.services.flows import flow_report
    from visual_agent_forge.schemas.flow_runs import FlowRunState, StepRunState, StepRunStatus

    rows = [{"url": "https://arxiv.org/pdf/2406.08223", "title": "LLMs and KGs interplay"},
            {"url": "https://a.org/b", "title": "Other"}]
    run = FlowRunState(
        execution_id="r", flow_id="collect_sources", session_id="s", output="Added 30 of 32 sources.",
        results={"rows": rows,
                 "sources": [{"url": rows[0]["url"], "text": "Page text. " * 4000 + "LLMs and KGs interplay"}],
                 "added": [{"error": "403 for https://arxiv.org/pdf/2406.08223"}, {"path": "ontology/b.md"}]},
        steps={"added[0].knowledge_add": StepRunState(step_id="knowledge_add", path="added[0].knowledge_add", step_type="tool",
                                                      status=StepRunStatus.FAILED,
                                                      result={"error": "403 for https://arxiv.org/pdf/2406.08223"})},
        top_level_steps=["rows", "sources", "added"])
    found = _find_in_steps(run, "2406.08223", "the result", flow_report, 8000)
    # The smallest of the top-level steps; a loop's inner path only repeats its hit
    assert found.startswith("'2406.08223' is not in the result; it is in step 'added' (1 hit, ")
    assert "also in 'rows' (1 hit, " in found and "'sources' (1 hit, " in found and "added[0]" not in found
    assert "403 for https://arxiv.org/pdf/2406.08223" in found.split("Its parts:")[1]
    title = _find_in_steps(run, "kgs interplay", "the result", flow_report, 8000)
    assert "it is in step 'rows' (1 hit" in title and "https://arxiv.org/pdf/2406.08223" in title
    # Looked for in one step: the others are searched, that one not again
    assert "is not in step 'added'; it is in step 'rows'" in _find_in_steps(
        run, "kgs interplay", "step 'added'", flow_report, 8000, skip="added")
    assert _find_in_steps(run, "Traumdeutung", "the result", flow_report, 8000).startswith(
        "'Traumdeutung' is not in the result nor in any step's result. Steps with results: rows, sources, added")


def test_a_long_result_shows_its_end_and_its_sections():
    """A dossier ends with its check and the sources not used: from its
    start alone Trico explained a dossier he had not read."""
    from visual_agent_forge.backend.services.flows import flow_report
    from visual_agent_forge.schemas.flow_runs import FlowRunState, FlowRunStatus

    dossier = ("# Berufung\n\n## Einleitung\n\n" + "Text. " * 1500 + "\n\n## Nicht verwendete Quellen\n\n"
               "- [Traumdeutung.md]: passt nicht zur Frage.\n\n---\n\n## Check (by code, no model)\n\n"
               "- Neither cited nor named with a reason: 5ms.ch.md")
    run = FlowRunState(execution_id="r", flow_id="f", session_id="s", status=FlowRunStatus.COMPLETED,
                       output=dossier)
    note = flow_report.describe(run, "Synthesize documents", with_steps=True)
    assert "- Neither cited nor named with a reason: 5ms.ch.md" in note and "passt nicht zur Frage" in note
    assert ("Its sections (get_flow_run with find='<heading>' reads one): Berufung · Einleitung · "
            "Nicht verwendete Quellen · Check (by code, no model).") in note
    # Read as a step's result (get_flow_run step='report'): the first page brings the end along
    first = flow_report.page(dossier, 0, "get_flow_run(execution_id, step='report', start={next})")
    assert "- Neither cited nor named with a reason: 5ms.ch.md" in first and "step='report', start=5000" in first
