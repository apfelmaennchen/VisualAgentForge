"""Loop on_error (fail / continue / collect) and sub-flows (`type: flow`,
and a loop running a flow per item)."""

import asyncio

import pytest

from flow_helpers import agent, flow, make_executor, make_project, make_run
from visual_agent_forge.backend.services.flows.flow_check_service import check_flow
from visual_agent_forge.schemas.flow_runs import FlowRunStatus, StepRunStatus
from visual_agent_forge.schemas.flows import FlowConfig


def run_sync(coro):
    return asyncio.run(coro)


def loop(on_error="fail", concurrency=1, **extra):
    return {"id": "loop", "type": "loop", "over": ["a", "b", "c"], "item_var": "topic",
            "on_error": on_error, "concurrency": concurrency,
            "steps": [agent("research", topic="{{ topic }}")], **extra}


# --- on_error ---------------------------------------------------------------------


@pytest.mark.parametrize("concurrency", [1, 3])
def test_on_error_fail_stops_the_run(tmp_path, concurrency):
    executor, echo = make_executor()
    echo.fail_paths = {"loop[1].research"}
    cfg = flow(loop(concurrency=concurrency), agent("after"))
    run = make_run(cfg)
    run_sync(executor.execute(run, cfg, make_project(tmp_path)))
    assert run.status is FlowRunStatus.FAILED and "loop[1].research" in run.error


@pytest.mark.parametrize("concurrency", [1, 3])
def test_on_error_continue_leaves_failed_iterations_out(tmp_path, concurrency):
    executor, echo = make_executor()
    echo.fail_paths = {"loop[1].research"}
    cfg = flow(loop("continue", concurrency), agent("after", n="{{ steps.loop | length }}"))
    run = make_run(cfg)
    run_sync(executor.execute(run, cfg, make_project(tmp_path)))
    assert run.status is FlowRunStatus.COMPLETED
    assert [r["topic"] for r in run.results["loop"]] == ["a", "c"]  # all iterations ran
    assert run.results["after"]["n"] == 2
    # The failure stays visible in the run
    assert run.steps["loop[1].research"].status is StepRunStatus.FAILED
    assert run.steps["loop"].status is StepRunStatus.COMPLETED
    assert run.steps["loop"].inputs["failed_iterations"] == 1


def test_on_error_collect_keeps_the_positions(tmp_path):
    executor, echo = make_executor()
    echo.fail_paths = {"loop[0].research"}
    cfg = flow(loop("collect"))
    run = make_run(cfg)
    run_sync(executor.execute(run, cfg, make_project(tmp_path)))
    first, second, _ = run.results["loop"]
    assert first == {"error": "boom in loop[0].research", "failed_step": "loop[0].research", "item": "a"}
    assert second["topic"] == "b"


def test_on_error_only_for_loops_and_known_modes():
    with pytest.raises(ValueError, match="only available for loop"):
        flow({**agent("x"), "on_error": "continue"})
    with pytest.raises(ValueError, match="on_error must be one of"):
        flow(loop("ignore"))


# --- sub-flows --------------------------------------------------------------------

ENRICH = """---
id: enrich
name: Enrich
inputs:
  - name: topic
    type: text
    required: true
  - name: depth
    type: number
    default: 2
output: summarize
steps:
  - id: research
    type: agent
    agent_id: a
    task_id: t
    inputs:
      topic: "{{ inputs.topic }}"
      depth: "{{ inputs.depth }}"
  - id: summarize
    type: agent
    agent_id: a
    task_id: t
    inputs:
      text: "{{ steps.research.topic }} ({{ steps.research.depth }})"
---
"""


@pytest.fixture
def project(tmp_path):
    project = make_project(tmp_path)
    (project.flows_dir).mkdir(parents=True, exist_ok=True)
    (project.flows_dir / "enrich.md").write_text(ENRICH, encoding="utf-8")
    return project


def test_a_flow_step_runs_the_flow_and_returns_its_output(project):
    executor, echo = make_executor()
    cfg = flow({"id": "sub", "type": "flow", "flow_ref": "enrich", "inputs": {"topic": "heat pumps"}},
               agent("after", got="{{ steps.sub.text }}"))
    run = make_run(cfg)
    run_sync(executor.execute(run, cfg, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error
    # Declared inputs: the default for depth, a number
    assert run.steps["sub.research"].inputs == {"topic": "heat pumps", "depth": 2}
    assert run.results["sub"]["text"] == "heat pumps (2)"  # output: summarize
    assert run.results["after"]["got"] == "heat pumps (2)"
    assert "research" not in run.results  # the sub-flow's steps stay in its scope


def test_sub_flow_inputs_are_checked(project):
    executor, _ = make_executor()
    cfg = flow({"id": "sub", "type": "flow", "flow_ref": "enrich", "inputs": {"topik": "x"}})
    run = make_run(cfg)
    run_sync(executor.execute(run, cfg, project))
    assert run.status is FlowRunStatus.FAILED and "Unknown field(s): topik" in run.error


def test_a_flow_cannot_run_itself(project):
    (project.flows_dir / "selfish.md").write_text(
        "---\nid: selfish\nname: S\nsteps:\n  - id: again\n    type: flow\n    flow_ref: selfish\n---\n",
        encoding="utf-8",
    )
    executor, _ = make_executor()
    cfg = flow({"id": "start", "type": "flow", "flow_ref": "selfish"})
    run = make_run(cfg)
    run_sync(executor.execute(run, cfg, project))
    assert run.status is FlowRunStatus.FAILED and "would run itself (f > selfish > selfish)" in run.error


def test_a_loop_runs_a_flow_per_item_with_on_error(project):
    executor, echo = make_executor()
    echo.fail_paths = {"loop[1].enrich.research"}
    cfg = flow({"id": "loop", "type": "loop", "over": ["a", "b", "c"], "item_var": "topic",
                "flow_ref": "enrich", "on_error": "collect"})
    run = make_run(cfg)
    run_sync(executor.execute(run, cfg, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error
    results = run.results["loop"]
    assert results[0]["text"] == "a (2)" and results[2]["text"] == "c (2)"
    assert results[1]["failed_step"] == "loop[1].enrich.research"


def test_the_check_knows_flow_steps(project):
    cfg = flow({"id": "sub", "type": "flow", "flow_ref": "enrich", "inputs": {"depth": 3, "extra": 1}},
               {"id": "missing", "type": "flow", "flow_ref": "nope"})
    messages = [(p.severity, p.message) for p in check_flow(cfg, project)]
    assert ("error", "Flow 'enrich' needs input 'topic', but it is not mapped.") in messages
    assert ("error", "Flow 'enrich' has no input 'extra' (inputs: depth, topic).") in messages
    assert any(sev == "error" and "Flow 'nope' not found" in m for sev, m in messages)
