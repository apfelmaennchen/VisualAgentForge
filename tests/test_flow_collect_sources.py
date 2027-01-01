"""*Collect sources* with OpenAlex: the same queries find papers too, read
from their PDF; a URL the knowledge base holds already is not read, rated
or added again, and the review names it."""

import asyncio

from test_template_flows import Rater, SourceTools, load, project, start_inputs  # noqa: F401
from visual_agent_forge.backend.services.flows.flow_executor_service import FlowExecutorService
from visual_agent_forge.schemas.flow_runs import FlowRunState, FlowRunStatus
from visual_agent_forge.schemas.flows import StepType


def _run(project, tools, **inputs):  # noqa: F811
    flow = load(project, "collect_sources")
    executor = FlowExecutorService()
    executor.register_custom_handler(StepType.TOOL, tools)
    executor.register_custom_handler(StepType.AGENT, Rater())
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s", inputs=start_inputs(flow, {
        "topic": "calling", "queries": ["first", "second"], **inputs}))
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.AWAITING_INPUT, run.error
    return run


def test_papers_only_when_asked_and_by_their_pdf(project):  # noqa: F811
    off = SourceTools()
    run = _run(project, off)
    assert "openalex_search" not in off.calls and run.results["paper_queries"] == []
    assert "OpenAlex searched" not in run.steps["review"].request["message"]

    on = SourceTools()
    run = _run(project, on, papers=True)
    # Short English terms derived by one agent call, one search each, named in the review
    assert run.results["paper_queries"] == ['"career calling"', "calling work meaning"]
    assert on.calls.count("openalex_search") == 2
    assert 'OpenAlex searched: "career calling" · calling work meaning' in run.steps["review"].request["message"]
    urls = [c["url"] for c in run.results["candidates"]["candidates"]]
    # The PDF, not the catalogue page; a paper whose page is a web hit already counts once
    assert "https://arxiv.org/pdf/1.pdf" in urls and "https://openalex.org/W1" not in urls
    assert "https://a.org/long/" not in urls and urls.count("https://a.org/long") == 1
    assert "https://arxiv.org/pdf/1.pdf" in [s["url"] for s in run.results["sources"]]


def test_a_url_in_the_knowledge_base_is_left_out_and_named(project):  # noqa: F811
    tools = SourceTools(known=["https://a.org/long/"])
    run = _run(project, tools)
    assert "https://a.org/long" not in [c["url"] for c in run.results["candidates"]["candidates"]]
    assert run.results["candidates"]["known"] == ["https://a.org/long"]
    message = run.steps["review"].request["message"]
    assert "Left out, in the knowledge base already: https://a.org/long" in message
    assert "| Long A | https://a.org/long |" not in message



def test_the_folder_is_chosen_in_the_review(project):  # noqa: F811
    """Restarted from the review, the same candidates go into another
    folder: the input alone could not be changed on a restart."""
    from test_template_flows import answer_review

    tools = SourceTools()
    flow = load(project, "collect_sources")
    executor = FlowExecutorService()
    executor.register_custom_handler(StepType.TOOL, tools)
    executor.register_custom_handler(StepType.AGENT, Rater())
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s", inputs=start_inputs(flow, {
        "topic": "calling", "queries": ["first"], "folder": "calling"}))
    asyncio.run(executor.execute(run, flow, project))
    form = {f["name"]: f for f in run.steps["review"].request["form"]}
    assert form["folder"]["default"] == "calling"
    # Keeping none passes the form's check: every candidate may be off the topic
    from visual_agent_forge.schemas.forms import FormField, validate_form_values
    form = [FormField.model_validate(f) for f in run.steps["review"].request["form"]]
    assert validate_form_values(form, {"keep": [], "folder": "careers"})["keep"] == []
    answer_review(executor, run, flow, project, "review", {"keep": ["https://a.org/long"], "folder": "careers"})
    assert [(a["source"], a["folder"]) for a in tools.added] == [("https://a.org/long", "careers")]


def test_a_url_waiting_for_its_file_is_left_out_and_named(project):  # noqa: F811
    run = _run(project, SourceTools(waiting=["https://c.org/off"]))
    assert "https://c.org/off" not in [c["url"] for c in run.results["candidates"]["candidates"]]
    assert ("Left out, waiting for a file you upload (Knowledge › Files): https://c.org/off"
            in run.steps["review"].request["message"])


def test_a_source_not_loaded_is_named_as_waiting_in_the_result(project):  # noqa: F811
    """A kept source that fails to load leaves a placeholder (the tool's
    job); the result says so instead of red boxes inside the run."""
    from test_template_flows import answer_review

    tools = SourceTools(fail=["https://c.org/off"])
    run = _run(project, tools)
    flow = load(project, "collect_sources")
    executor = FlowExecutorService()
    executor.register_custom_handler(StepType.TOOL, tools)
    executor.register_custom_handler(StepType.AGENT, Rater())
    answer_review(executor, run, flow, project, "review",
                  {"keep": ["https://a.org/long", "https://c.org/off"], "folder": "sources"})
    assert all(a["placeholder_if_failed"] is True for a in tools.added)
    summary = run.results["summary"]
    assert summary.startswith("Added 1 of 2 sources to knowledge/sources.")
    assert "1 could not be loaded. Each waits as a placeholder in Knowledge › Files" in summary
    assert summary.endswith("- https://c.org/off: 403 Forbidden")
