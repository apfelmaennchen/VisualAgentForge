"""The flow's result (`output:`): chosen at completion, shown in the run view."""

import asyncio

import pytest

from flow_helpers import agent, flow, make_executor, make_project, make_run
from test_flow_check import FLOW_OK, problems, project  # noqa: F401 (fixture)
from visual_agent_forge.frontend.components.flow_ui import flow_result as view
from visual_agent_forge.schemas.flow_runs import FlowRunState, FlowRunStatus, StepRunState
from visual_agent_forge.schemas.flows import FlowConfig


def finish(cfg, tmp_path, inputs=None):
    executor, _ = make_executor()
    run = make_run(cfg, inputs or {"topic": "tesa"})
    asyncio.run(executor.execute(run, cfg, make_project(tmp_path)))
    assert run.status is FlowRunStatus.COMPLETED
    return run


def with_output(cfg: FlowConfig, output: str) -> FlowConfig:
    return cfg.model_copy(update={"output": output})


def test_default_is_the_last_step_with_a_result(tmp_path):
    run = finish(flow(agent("draft", topic="{{ topic }}"), agent("summary", text="{{ steps.draft.topic }}")), tmp_path)
    assert (run.output_from, run.output, run.output_error) == ("summary", {"step": "summary", "text": "tesa"}, None)


def test_declared_step_and_expression(tmp_path):
    cfg = flow(agent("draft", topic="{{ topic }}"), agent("mail", to="x"))
    run = finish(with_output(cfg, "draft"), tmp_path)
    assert (run.output_from, run.output) == ("draft", {"step": "draft", "topic": "tesa"})
    run = finish(with_output(cfg, "{{ steps.draft.topic }}"), tmp_path)
    assert (run.output_from, run.output) == ("{{ steps.draft.topic }}", "tesa")
    run = finish(with_output(cfg, "steps.draft.topic"), tmp_path)  # braces are optional
    assert run.output == "tesa"


def test_an_output_that_cannot_be_evaluated_does_not_fail_the_run(tmp_path):
    run = finish(with_output(flow(agent("draft")), "{{ steps.draft.missing }}"), tmp_path)
    assert run.output is None and "missing" in run.output_error


def test_review_steps_do_not_count_and_restart_forgets_the_output():
    run = FlowRunState(execution_id="r", flow_id="f", session_id="s", top_level_steps=["draft", "review"])
    run.steps = {
        "draft": StepRunState(path="draft", step_id="draft", step_type="agent"),
        "review": StepRunState(path="review", step_id="review", step_type="hitl"),
    }
    run.results = {"draft": "text", "review": {"decision": "approve"}}
    assert run.default_output_step() == "draft"
    run.output, run.output_from = "text", "draft"
    run.purge_from(1)
    assert run.output is None and run.output_from is None


@pytest.mark.parametrize("output,expected", [
    ("shout", []),
    ("{{ steps.search.summary }}", []),
    ("nope", [("error", None, "output", "output: 'nope' is not a top-level step (search, shout).")]),
    ("{{ steps.nope }}", [("error", None, "output",
                          "'steps.nope' is not available here (unknown, later, or inside another loop). Steps before this one: search, shout.")]),
])
def test_check(project, output, expected):  # noqa: F811
    text = FLOW_OK.replace("name: OK\n", f"name: OK\noutput: \"{output}\"\n")
    assert problems(project, text) == expected


# --- result view (no browser) ---------------------------------------------------




def old_run():
    """A run finished before flows had an output field."""
    run = FlowRunState(execution_id="r", flow_id="f", session_id="s", top_level_steps=["a", "b"])
    run.steps = {k: StepRunState(path=k, step_id=k, step_type="agent") for k in ("a", "b")}
    run.results = {"a": "text a", "b": "text b"}
    return run


def test_result_view_helpers():
    run = old_run()
    assert view.run_output(run) == ("text b", "b")  # default rule for old runs
    run.output, run.output_from = "text a", "a"
    assert view.run_output(run) == ("text a", "a")
    assert view.table_rows([{"a": 1}, {"a": 2}]) == [{"a": 1}, {"a": 2}]
    assert view.table_rows([{"a": {"nested": 1}}]) is None and view.table_rows("x") is None
    assert view.as_text("# Hi") == ("# Hi", "md")
    assert view.as_text({"a": 1}) == ('{\n  "a": 1\n}', "json")
