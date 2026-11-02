"""
Visual Agent Forge - Step Runner
================================
Runs a single flow step with full state bookkeeping: creates/updates its
StepRunState, resolves inputs, dispatches to the handler, records the result
or error and notifies the listener. Used for top-level steps by the executor
and for nested steps by container handlers (loop, condition).

Replay: a step whose state is already COMPLETED is not executed again; its
stored result is reused. This is what makes resuming cheap and safe: after a
failure, a pause or a human answer, the container step (loop, condition)
runs again, but only its unfinished children do real work. Restarting from a
step removes the states first (FlowRunState.purge_from).
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import (
    generate_job_id,
)
from visual_agent_forge.backend.services.flows.input_resolver_service import (
    InputResolverService,
)
from visual_agent_forge.backend.services.flows.step_handlers.base import (
    FlowExecutionContext,
)
from visual_agent_forge.schemas.flow_runs import StepRunState, StepRunStatus, utc_now
from visual_agent_forge.schemas.flows import FlowStep

if TYPE_CHECKING:
    from visual_agent_forge.backend.services.flows.step_handlers.dispatcher import (
        NodeDispatcher,
    )


class AwaitingInputError(Exception):
    """A step waits for a human answer (HITL). Not a failure: the run stops
    with status awaiting_input and continues once the answer is submitted."""

    def __init__(self, path: str) -> None:
        self.path = path
        super().__init__(f"Step '{path}' awaits input")


class FlowPausedError(Exception):
    """A pause was asked for: raised before the next step that would do
    work, at any depth. Not a failure: the run stops with status paused;
    resuming runs the container steps again, and what finished is replayed
    from its stored result."""

    def __init__(self, path: str) -> None:
        self.path = path
        super().__init__(f"Paused before step '{path}'")


class StepFailedError(Exception):
    """A step failed. Carries the path of the step that actually failed
    (innermost, e.g. "research_loop[1].websearch")."""

    def __init__(self, path: str, cause: BaseException) -> None:
        self.path = path
        self.cause = cause
        super().__init__(f"Step '{path}' failed: {cause}")


async def run_step(
    dispatcher: NodeDispatcher,
    input_resolver: InputResolverService,
    step: FlowStep,
    step_index: int,
    context: FlowExecutionContext,
) -> Any:
    """Executes one step in the given context and returns its result.

    On success the result is also stored in context.scope_results[step.id] so
    following steps of the same scope can reference it.

    Raises StepFailedError on failure; asyncio.CancelledError is propagated
    after the step has been marked as cancelled.
    """
    path = context.path_for(step.id)
    existing = context.run.steps.get(path)
    if existing is not None and existing.status is StepRunStatus.COMPLETED:
        context.scope_results[step.id] = existing.result
        return existing.result
    if context.pause_requested():
        raise FlowPausedError(path)

    state = existing or StepRunState(
        path=path,
        step_id=step.id,
        step_type=step.type.value,
        name=step.name,
    )
    state.status = StepRunStatus.RUNNING
    state.attempt += 1
    state.job_id = generate_job_id()
    state.session_id = context.session_id
    state.inputs = None
    state.result = None
    state.telemetry = None
    state.error = None
    state.request = None
    state.started_at = utc_now()
    state.finished_at = None
    context.run.steps[path] = state

    try:
        resolved_inputs = input_resolver.resolve_step_inputs(
            step=step,
            step_results=context.scope_results,
            initial_inputs=context.scope_inputs,
        )
        state.inputs = resolved_inputs
        await context.notify_step(state)

        result = await dispatcher.dispatch(
            step=step,
            step_index=step_index,
            context=context,
            resolved_inputs=resolved_inputs,
        )
    except asyncio.CancelledError:
        state.status = StepRunStatus.CANCELLED
        state.finished_at = utc_now()
        await context.notify_step(state)
        raise
    except AwaitingInputError:
        # The HITL step itself or a step nested in this container waits.
        state.status = StepRunStatus.AWAITING_INPUT
        await context.notify_step(state)
        raise
    except FlowPausedError:
        # A step nested in this container did not start: it runs on resume
        state.status = StepRunStatus.PENDING
        await context.notify_step(state)
        raise
    except StepFailedError as exc:
        # A nested step failed; mark this container step failed as well but
        # keep reporting the innermost path.
        _mark_failed(state, exc.cause)
        await context.notify_step(state)
        raise
    except Exception as exc:
        _mark_failed(state, exc)
        await context.notify_step(state)
        raise StepFailedError(path, exc) from exc

    state.status = StepRunStatus.COMPLETED
    state.result = result
    state.finished_at = utc_now()
    context.scope_results[step.id] = result
    await context.notify_step(state)
    return result


async def run_step_sequence(
    dispatcher: NodeDispatcher,
    input_resolver: InputResolverService,
    steps: list[FlowStep],
    context: FlowExecutionContext,
) -> Any:
    """Runs a block of steps (loop body, condition branch) one after another
    in the given context and returns the last result that is not None: a
    trailing condition whose branch did not run (e.g. "mail it only if
    asked") must not blank out the result before it."""
    last_result: Any = None
    for index, step in enumerate(steps):
        result = await run_step(dispatcher, input_resolver, step, index, context)
        if result is not None:
            last_result = result
    return last_result


def _mark_failed(state: StepRunState, exc: BaseException) -> None:
    state.status = StepRunStatus.FAILED
    state.error = str(exc) or type(exc).__name__
    state.finished_at = utc_now()
