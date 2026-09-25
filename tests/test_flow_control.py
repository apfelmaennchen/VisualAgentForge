"""Condition steps, replay of completed steps and the strict input resolver."""

import asyncio

import pytest

from flow_helpers import agent, flow, make_executor, make_project, make_run
from visual_agent_forge.backend.services.flows.input_resolver_service import (
    InputResolverService,
    TemplateResolveError,
)
from visual_agent_forge.schemas.flow_runs import FlowRunStatus, StepRunStatus
from visual_agent_forge.schemas.flows import FlowStep


def run_sync(coro):
    return asyncio.run(coro)


def condition(step_id, expr, then=None, otherwise=None, **extra):
    step = {"id": step_id, "type": "condition", "condition": expr, **extra}
    if then is not None:
        step["then"] = then
    if otherwise is not None:
        step["else"] = otherwise
    return step


# --- resolver ------------------------------------------------------------------


def test_pure_expression_keeps_native_values():
    resolver = InputResolverService()
    ctx = resolver.build_context({"a": {"items": [1, 2], "n": 3}}, {"topic": "x"})
    assert resolver.resolve_value("{{ steps.a.items }}", ctx) == [1, 2]
    assert resolver.resolve_value("{{ steps.a.n }}", ctx) == 3
    assert resolver.resolve_value("About {{ topic }}", ctx) == "About x"
    # JSON text (typical agent output) is still passed on as data
    ctx2 = resolver.build_context({"a": '["p", "q"]'}, {})
    assert resolver.resolve_value("{{ steps.a }}", ctx2) == ["p", "q"]


@pytest.mark.parametrize("template", ["{{ tpoic }}", "About {{ tpoic }}", "{{ steps.a.missing }}"])
def test_undefined_names_raise(template):
    resolver = InputResolverService()
    ctx = resolver.build_context({"a": {"n": 1}}, {"topic": "x"})
    with pytest.raises(TemplateResolveError):
        resolver.resolve_value(template, ctx)


def test_evaluate_accepts_braces_or_bare_expression():
    resolver = InputResolverService()
    ctx = resolver.build_context({"c": {"category": "invoice"}}, {})
    assert resolver.evaluate("steps.c.category == 'invoice'", ctx) is True
    assert resolver.evaluate("{{ steps.c.category == 'offer' }}", ctx) is False


# --- condition -------------------------------------------------------------------


def test_condition_runs_matching_branch_and_returns_its_result(tmp_path):
    executor, echo = make_executor()
    cfg = flow(
        agent("classify", category="invoice"),
        condition(
            "route",
            "steps.classify.category == 'invoice'",
            then=[agent("book", what="{{ steps.classify.category }}")],
            otherwise=[agent("reply")],
        ),
        agent("after", prev="{{ steps.route.what }}"),
    )
    run = make_run(cfg)
    run_sync(executor.execute(run, cfg, make_project(tmp_path)))

    assert run.status is FlowRunStatus.COMPLETED
    assert [c[0] for c in echo.calls] == ["classify", "route.then.book", "after"]
    assert run.steps["route"].inputs == {"condition": True, "branch": "then"}
    assert run.results["route"] == {"step": "book", "what": "invoice"}
    assert run.results["after"]["prev"] == "invoice"
    assert "book" not in run.results  # branch results stay in the branch
    assert run.steps["route.then.book"].session_id == "sess"


def test_condition_else_and_empty_branch(tmp_path):
    executor, echo = make_executor()
    cfg = flow(
        agent("classify", category="offer"),
        condition("route", "{{ steps.classify.category == 'invoice' }}", then=[agent("book")]),
    )
    run = make_run(cfg)
    run_sync(executor.execute(run, cfg, make_project(tmp_path)))

    assert run.status is FlowRunStatus.COMPLETED
    assert run.steps["route"].inputs["branch"] == "else"
    assert run.results["route"] is None
    assert [c[0] for c in echo.calls] == ["classify"]


def test_condition_with_typo_fails_the_step(tmp_path):
    executor, _ = make_executor()
    cfg = flow(agent("classify"), condition("route", "steps.clasify.x == 1", then=[agent("b")]))
    run = make_run(cfg)
    run_sync(executor.execute(run, cfg, make_project(tmp_path)))

    assert run.status is FlowRunStatus.FAILED
    assert run.steps["route"].status is StepRunStatus.FAILED
    assert "clasify" in run.error


def test_condition_schema_requires_expression_and_branch():
    with pytest.raises(ValueError):
        FlowStep.model_validate({"id": "c", "type": "condition", "then": [agent("a")]})
    with pytest.raises(ValueError):
        FlowStep.model_validate({"id": "c", "type": "condition", "condition": "true"})
    # legacy key
    step = FlowStep.model_validate(
        {"id": "c", "type": "condition", "condition_expr": "true", "else": [agent("a")]}
    )
    assert step.condition == "true" and step.else_steps[0].id == "a"


# --- replay ------------------------------------------------------------------------


def test_resume_replays_completed_loop_iterations(tmp_path):
    executor, echo = make_executor()
    loop = {
        "id": "loop",
        "type": "loop",
        "over": ["x", "y", "z"],
        "item_var": "topic",
        "steps": [agent("research", topic="{{ topic }}")],
    }
    cfg = flow(loop)
    run = make_run(cfg)
    project = make_project(tmp_path)
    echo.fail_paths = {"loop[1].research"}
    run_sync(executor.execute(run, cfg, project))
    assert run.status is FlowRunStatus.FAILED

    echo.fail_paths = set()
    echo.calls.clear()
    run_sync(executor.execute(run, cfg, project))
    assert run.status is FlowRunStatus.COMPLETED
    # Only the failed and the never-started iteration did real work
    assert [c[0] for c in echo.calls] == ["loop[1].research", "loop[2].research"]
    assert [r["topic"] for r in run.results["loop"]] == ["x", "y", "z"]
    assert run.steps["loop[0].research"].attempt == 1


# --- HITL ------------------------------------------------------------------------------


def test_hitl_in_loop_all_iterations_wait_then_continue(tmp_path):
    executor, echo = make_executor()
    loop = {
        "id": "loop",
        "type": "loop",
        "over": ["x", "y"],
        "item_var": "topic",
        "steps": [
            agent("draft", topic="{{ topic }}"),
            {"id": "ok", "type": "hitl", "message": "Is {{ topic }} fine?",
             "form": [{"name": "fine", "type": "bool"}]},
            agent("final", fine="{{ steps.ok.fine }}"),
        ],
    }
    cfg = flow(loop, agent("after"))
    run = make_run(cfg)
    project = make_project(tmp_path)
    run_sync(executor.execute(run, cfg, project))

    assert run.status is FlowRunStatus.AWAITING_INPUT
    assert run.steps["loop"].status is StepRunStatus.AWAITING_INPUT
    waiting = [p for p, s in run.steps.items() if s.status is StepRunStatus.AWAITING_INPUT]
    assert waiting == ["loop", "loop[0].ok", "loop[1].ok"]
    assert run.steps["loop[1].ok"].request["message"] == "Is y fine?"
    assert [c[0] for c in echo.calls] == ["loop[0].draft", "loop[1].draft"]

    # answer the first one only (what FlowRunManager.submit_input does)
    state = run.steps["loop[0].ok"]
    state.result, state.status = {"fine": True}, StepRunStatus.COMPLETED
    echo.calls.clear()
    run_sync(executor.execute(run, cfg, project))
    assert run.status is FlowRunStatus.AWAITING_INPUT
    assert [c[0] for c in echo.calls] == ["loop[0].final"]

    state = run.steps["loop[1].ok"]
    state.result, state.status = {"fine": False}, StepRunStatus.COMPLETED
    echo.calls.clear()
    run_sync(executor.execute(run, cfg, project))
    assert run.status is FlowRunStatus.COMPLETED
    assert [c[0] for c in echo.calls] == ["loop[1].final", "after"]
    assert [r["fine"] for r in run.results["loop"]] == [True, False]
