"""Tests for FlowExecutorService, the step runner and the loop handler."""

import asyncio

import pytest

from flow_helpers import (
    RecordingListener,
    agent,
    flow,
    make_executor,
    make_project,
    make_run,
)
from visual_agent_forge.schemas.flow_runs import FlowRunStatus, StepRunStatus


def run_sync(coro):
    return asyncio.run(coro)


def test_runs_steps_in_order_and_passes_results(tmp_path):
    executor, echo = make_executor()
    cfg = flow(agent("a", topic="{{ topic }}"), agent("b", prev="{{ steps.a.topic }}"))
    run = make_run(cfg, {"topic": "tesa"})
    listener = RecordingListener()

    run_sync(executor.execute(run, cfg, make_project(tmp_path), listener))

    assert run.status is FlowRunStatus.COMPLETED
    assert [c[0] for c in echo.calls] == ["a", "b"]
    assert run.results["b"]["prev"] == "tesa"
    assert run.steps["a"].status is StepRunStatus.COMPLETED
    assert run.steps["a"].job_id and run.steps["a"].session_id == "sess"
    assert run.steps["b"].inputs == {"prev": "tesa"}
    assert listener.step_events == [
        ("a", "running"), ("a", "completed"), ("b", "running"), ("b", "completed")
    ]
    assert listener.run_events == ["running", "completed"]


def test_failure_marks_run_failed_and_resume_retries(tmp_path):
    executor, echo = make_executor()
    cfg = flow(agent("a"), agent("b"), agent("c"))
    run = make_run(cfg)
    echo.fail_paths = {"b"}
    project = make_project(tmp_path)

    run_sync(executor.execute(run, cfg, project))
    assert run.status is FlowRunStatus.FAILED
    assert "b" in run.error and "boom" in run.error
    assert run.current_index == 1
    assert run.steps["b"].status is StepRunStatus.FAILED
    assert "c" not in run.steps

    echo.fail_paths = set()
    run_sync(executor.execute(run, cfg, project))
    assert run.status is FlowRunStatus.COMPLETED
    assert run.steps["b"].attempt == 2
    assert run.error is None


def test_auto_pause_and_pause_request(tmp_path):
    executor, _ = make_executor()
    cfg = flow(agent("a"), agent("b"), agent("c"))
    project = make_project(tmp_path)

    run = make_run(cfg)
    run.auto_pause_after_step = True
    run_sync(executor.execute(run, cfg, project))
    assert (run.status, run.current_index) == (FlowRunStatus.PAUSED, 1)

    executor, echo = make_executor()
    run2 = make_run(cfg)
    # Asked while "a" runs: the run stops before "b"
    run_sync(executor.execute(run2, cfg, project, pause_requested=lambda: bool(echo.calls)))
    assert (run2.status, run2.current_index) == (FlowRunStatus.PAUSED, 1)
    assert "b" not in run2.steps
    run_sync(executor.execute(run2, cfg, project))
    assert run2.status is FlowRunStatus.COMPLETED
    assert [c[0] for c in echo.calls] == ["a", "b", "c"]


def test_a_pause_takes_effect_inside_a_loop(tmp_path):
    """A loop of agent calls stops at its next step, not after the whole
    loop (a run of four documents went on for minutes after Pause)."""
    executor, echo = make_executor()
    cfg = flow(agent("topics", names='["x", "y", "z"]'), LOOP, agent("summary"))
    run = make_run(cfg)
    project = make_project(tmp_path)

    # Asked during the first iteration's agent call
    run_sync(executor.execute(run, cfg, project, pause_requested=lambda: len(echo.calls) >= 2))
    assert (run.status, run.current_index) == (FlowRunStatus.PAUSED, 1)
    assert run.steps["loop[0].research"].status is StepRunStatus.COMPLETED
    assert "loop[1].research" not in run.steps
    assert run.steps["loop"].status is StepRunStatus.PENDING  # not running, not failed

    run_sync(executor.execute(run, cfg, project))
    assert run.status is FlowRunStatus.COMPLETED
    # The finished iteration is replayed, not run again
    assert [c[0] for c in echo.calls] == ["topics", "loop[0].research", "loop[1].research", "loop[2].research", "summary"]
    assert [r["topic"] for r in run.results["loop"]] == ["x", "y", "z"]


def test_a_pause_lets_parallel_iterations_finish_their_step(tmp_path):
    executor, echo = make_executor()
    body = [agent("research", topic="{{ topic }}"), agent("write", topic="{{ topic }}")]
    cfg = flow(agent("topics", names='["x", "y", "z"]'), {**LOOP, "concurrency": 3, "steps": body})
    run = make_run(cfg)
    pause = {"asked": False}

    async def wait_for(count):
        while len(echo.calls) < count:
            await asyncio.sleep(0.01)

    async def scenario():
        echo.gate = asyncio.Event()
        task = asyncio.create_task(executor.execute(run, cfg, make_project(tmp_path),
                                                    pause_requested=lambda: pause["asked"]))
        await wait_for(1)  # "topics" waits at the gate
        first, echo.gate = echo.gate, asyncio.Event()
        first.set()
        await wait_for(4)  # all three iterations are in their research step
        pause["asked"] = True
        echo.gate.set()
        await task

    run_sync(scenario())
    assert run.status is FlowRunStatus.PAUSED
    # Each running iteration finished its research, none was cancelled, none wrote
    assert all(run.steps[f"loop[{i}].research"].status is StepRunStatus.COMPLETED for i in range(3))
    assert not any(state.status is StepRunStatus.CANCELLED for state in run.steps.values())
    assert not any(path.endswith(".write") for path in run.steps)


def test_cancel_marks_running_step_and_run(tmp_path):
    executor, echo = make_executor()
    echo.gate = None
    cfg = flow(agent("a"), agent("b"))
    run = make_run(cfg)

    async def scenario():
        echo.gate = asyncio.Event()  # blocks step "a"
        task = asyncio.create_task(executor.execute(run, cfg, make_project(tmp_path)))
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    run_sync(scenario())
    assert run.status is FlowRunStatus.CANCELLED
    assert run.steps["a"].status is StepRunStatus.CANCELLED


def test_restart_from_step_purges_downstream(tmp_path):
    executor, echo = make_executor()
    cfg = flow(agent("a"), agent("b"), agent("c"))
    run = make_run(cfg)
    project = make_project(tmp_path)
    run_sync(executor.execute(run, cfg, project))

    run.purge_from(1)
    assert set(run.results) == {"a"} and set(run.steps) == {"a"}
    echo.calls.clear()
    run_sync(executor.execute(run, cfg, project))
    assert [c[0] for c in echo.calls] == ["b", "c"]
    assert run.status is FlowRunStatus.COMPLETED


LOOP = {
    "id": "loop",
    "type": "loop",
    "over": "{{ steps.topics.names }}",
    "item_var": "topic",
    "steps": [agent("research", topic="{{ topic }}", n="{{ loop.index }}")],
}


@pytest.mark.parametrize("concurrency", [1, 3])
def test_loop_paths_sessions_and_results(tmp_path, concurrency):
    executor, echo = make_executor()
    cfg = flow(
        agent("topics", names='["x", "y", "z"]'),
        {**LOOP, "concurrency": concurrency},
        agent("summary", data="{{ steps.loop | length }}"),
    )
    run = make_run(cfg)
    run_sync(executor.execute(run, cfg, make_project(tmp_path)))

    assert run.status is FlowRunStatus.COMPLETED
    assert [r["topic"] for r in run.results["loop"]] == ["x", "y", "z"]
    assert run.steps["loop[1].research"].inputs == {"topic": "y", "n": 2}
    assert run.steps["loop[2].research"].session_id == "sess/loop_2"
    assert "research" not in run.results  # iteration results stay in their scope
    assert run.results["summary"]["data"] == 3


def test_loop_failure_reports_innermost_path(tmp_path):
    executor, echo = make_executor()
    cfg = flow(agent("topics", names='["x", "y"]'), LOOP, agent("after"))
    echo.fail_paths = {"loop[1].research"}
    run = make_run(cfg)
    run_sync(executor.execute(run, cfg, make_project(tmp_path)))

    assert run.status is FlowRunStatus.FAILED
    assert "loop[1].research" in run.error
    assert run.steps["loop"].status is StepRunStatus.FAILED
    assert run.current_index == 1


def test_loop_flow_ref_to_a_missing_flow_fails_loudly(tmp_path):
    # Loops run a flow per item since the sub-flow node (tests/test_flow_subflows.py)
    executor, _ = make_executor()
    cfg = flow({"id": "loop", "type": "loop", "over": [1], "flow_ref": "other"})
    run = make_run(cfg)
    run_sync(executor.execute(run, cfg, make_project(tmp_path)))
    assert run.status is FlowRunStatus.FAILED
    assert "loop[0].other" in run.error and "other" in run.error


def test_session_history_setting():
    from visual_agent_forge.backend.services.flows.step_handlers.agent_handler import (
        uses_session_history,
    )

    cfg = flow(agent("a"), {**agent("b"), "session_history": True})
    assert uses_session_history(cfg.steps[0], cfg) is False
    assert uses_session_history(cfg.steps[1], cfg) is True

    cfg_on = flow(agent("a"), {**agent("b"), "session_history": False})
    cfg_on.session_history = True
    assert uses_session_history(cfg_on.steps[0], cfg_on) is True
    assert uses_session_history(cfg_on.steps[1], cfg_on) is False
