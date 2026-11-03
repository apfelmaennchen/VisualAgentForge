"""The builder panel shows a Build a flow run's rounds: what ran, how long,
how many errors each check found; the conditions between the rounds are
not lines of their own."""

from datetime import datetime, timedelta, timezone

from visual_agent_forge.frontend.components.flow_ui.build_progress import progress
from visual_agent_forge.schemas.flow_runs import FlowRunState, StepRunState, StepRunStatus

T0 = datetime(2026, 10, 30, 9, 0, tzinfo=timezone.utc)


def state(path, step_type, seconds=None, status=StepRunStatus.COMPLETED, **extra):
    step_id = path.split(".")[-1]
    finished = T0 + timedelta(seconds=seconds) if seconds is not None else None
    return StepRunState(path=path, step_id=step_id, step_type=step_type, status=status,
                        started_at=T0 if seconds is not None else None, finished_at=finished, **extra)


def test_the_rounds_of_a_build_with_errors_per_check():
    run = FlowRunState(execution_id="r", flow_id="vaf_build_flow", session_id="s")
    for item in [
        state("blocks", "tool", 0.1),
        state("draft", "agent", 94, model="gemma4:26b"),
        state("check_1", "tool", 0.2, result={"errors": 2}),
        state("round_2", "condition", 141),
        state("round_2.then.correction_1", "agent", 140, model="gemma4:26b"),
        state("round_2.then.check_2", "tool", 0.1, result={"errors": 0}),
        state("result", "script", status=StepRunStatus.RUNNING),
    ]:
        run.steps[item.path] = item
    lines = [(line.label, line.status.value, line.detail) for line in progress(run)]
    assert lines == [
        ("Building blocks", "completed", "0 s"),
        ("Draft", "completed", "94 s · gemma4:26b"),
        ("Check 1", "completed", "0 s · 2 error(s)"),
        ("Correction 1", "completed", "140 s · gemma4:26b"),
        ("Check 2", "completed", "0 s · no errors"),
        ("Result", "running", ""),
    ]
