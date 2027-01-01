"""
Visual Agent Forge - Job Execution Service
==========================================
Runs one agent turn as a job: for a chat message, a Tasks-view run, a flow
step or a sub-agent. The job records itself in `agent_jobs`, writes the
turn into the session history while it runs (so a stopped or crashed turn
keeps its tool calls), streams its steps to the broadcaster and returns the
final answer (parsed JSON or text).

Threads: the ReAct orchestrator is synchronous (Ollama calls, tools), so a
job runs it in a worker thread via `asyncio.to_thread()`; the event loop
stays free for the UI and other jobs. Stream events go back to the loop
with `loop.call_soon_threadsafe()`. An async tool (`run_sub_agent`)
runs on the same loop too, so a sub-agent's job streams and stops like any
other job; the tool's thread waits for it and stops it with its parent.

Cancellation is cooperative: cancelling the job's asyncio task sets a
`threading.Event`; the thread checks it between two orchestrator steps
(and while it waits for an approval). An Ollama call or a tool that is
running finishes first.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.core.job_broadcaster import broadcaster
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.forge.ollama_agent.agent_factory import AgentFactory
from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import JobContext
from visual_agent_forge.backend.forge.ollama_agent.stream_sequencer import StreamSequencer
from visual_agent_forge.backend.core import agent_loader, project_events
from visual_agent_forge.backend.forge.tools import get_all_tools_map, resolve_tools
from visual_agent_forge.backend.forge.tools.tool_executor import (
    APPROVE_KEY,
    CANCEL_EVENT_KEY,
    EVENT_LOOP_KEY,
    EXTERNAL_SEEN_KEY,
    TOOL_LOG_KEY,
)
from visual_agent_forge.backend.models import AgentJob
from visual_agent_forge.backend.services.approval_service import ApprovalDecision, approval_registry
from visual_agent_forge.backend.services.job_slots import QueuedJob, job_slots, waiting_text
from visual_agent_forge.backend.services.db_services import (
    close_partial_turn,
    complete_turn_history,
    get_next_turn_index,
    get_ui_session_history,
    model_history,
    save_partial_steps,
    save_user_prompt_turn,
    start_assistant_message,
)
from visual_agent_forge.backend.services import model_requests, session_history, session_notices
from visual_agent_forge.backend.services.tool_call_log import make_tool_logger
from visual_agent_forge.config import settings
from visual_agent_forge.schemas.job_stream_event import (
    ErrorEvent,
    StopEvent,
    StreamUpdateEvent,
    TurnTelemetrySummary,
)
from visual_agent_forge.schemas.jobs import (
    FINAL_JOB_STATUSES,
    JOB_CANCELLED,
    JOB_COMPLETED,
    JOB_ERROR,
    JOB_STARTED,
)
from visual_agent_forge.schemas.dashboard import ProjectEvent
from visual_agent_forge.schemas.models import CLOUD_SETTING, cloud_allowed

# The asyncio task of every running job, so POST /jobs/{id}/cancel can
# cancel it. For a flow step this is the flow run's task: stopping the
# step stops the run.
RUNNING_TASKS: dict[str, asyncio.Task[Any]] = {}



def explain_error(err: Exception) -> str | None:
    """What to do about a known model error (Ollama's own text is short and
    technical); None for anything else."""
    status = getattr(err, "status_code", None)
    text = str(getattr(err, "error", "") or err)
    if status in (401, 403):
        return (f"Ollama refused the model ({status} {text}). A cloud model (…-cloud) needs "
                "'ollama signin' on this computer, or give the agent a local model.")
    if status == 400 and "does not support chat" in text:
        return (f"{text}: it is no chat model (probably an embeddings model). Give the agent a chat "
                "model in the inspector, or choose the default models again with 'vaf setup --models'.")
    if status == 404 and "not found" in text and "router's file" in text:
        return f"{text}: check the agent's model against the router's file, or pull it into Ollama."
    if status == 404 and "not found" in text:
        return f"{text}: pull it ('ollama pull <model>' or the Pull button in the UI) or choose another model."
    return None


class JobCancelled(asyncio.CancelledError):
    """Raised in the worker thread when the job was cancelled."""


def final_result(return_payload: Any) -> Any:
    """The job's result from the orchestrator's return value (the new
    messages): the last message's content, parsed if it is JSON."""
    if not isinstance(return_payload, list) or not return_payload:
        return return_payload
    last = return_payload[-1]
    content = last.get("content") if isinstance(last, dict) else getattr(last, "content", None)
    if isinstance(content, str):
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            return content
    return content if isinstance(content, (dict, list)) else None


class AgentJobRun:
    """One job while its worker thread runs. A class because the steps
    (record, history, approvals, stream, result) share the thread's DB
    session, the stream sequencer and the ids of the turn being written."""

    def __init__(self, job_ctx: JobContext, loop: asyncio.AbstractEventLoop, cancel_event: threading.Event):
        self.ctx = job_ctx
        self.job_id = job_ctx.job_id
        self.loop = loop
        self.cancel_event = cancel_event
        self.sequencer = StreamSequencer()
        self.db: Session | None = None
        self.job_record: AgentJob | None = None
        self.turn_id: int | None = None
        # The turn's assistant message, saved while the turn runs (status
        # running) so its tool calls stay recorded if it is cancelled or fails
        self.message_id: int | None = None
        self._saved_count = -1
        self._started = time.monotonic()
        self.options: dict[str, Any] = {}  # the turn's Ollama options, kept in its telemetry
        self.system_prompt: str | None = None  # kept in its telemetry if the project wants it
        self.history_report: dict[str, Any] = {}  # what of the earlier turns the model got
        # Where outside content in the turn's context came from (see
        # tool_executor.EXTERNAL_SEEN_KEY); filled when the turn starts
        self.external_seen: set[str] = set(job_ctx.external_seen or ())

    # --- the thread's body --------------------------------------------------

    def execute(self) -> Any:
        """Runs the turn (in the worker thread) and returns its result."""
        self.db = get_session_by_path(self.ctx.project.db_path)
        try:
            self._record_start()
            self._started = time.monotonic()
            ctx = self.ctx
            turn_index, messages = self._start_turn()
            # Its session's chat, open elsewhere (a flow's agent step), follows it
            # live; after the prompt is saved, so the chat's history shows it
            project_events.publish_from_thread(self.loop, ctx.project.id, ProjectEvent(
                kind="job_started", session_id=ctx.session_id, job_id=self.job_id, agent_id=ctx.agent_id))
            orchestrator = self._create_orchestrator()
            if hasattr(orchestrator, "client"):
                # Its last call, for the telemetry's "What the model got" (in memory only)
                # The earlier turns by number, so the dialog shows which messages are which turn
                earlier = [m["turn_index"] for m in messages[:-1]
                           if m.get("role") == "user" and m.get("turn_index") is not None]
                orchestrator.client = model_requests.RecordingClient(orchestrator.client, self.job_id, earlier)
            self.options = dict(getattr(orchestrator, "options", None) or {})
            if record_system_prompts(ctx.project):
                self.system_prompt = getattr(orchestrator, "system_instructions", None)
            origin = ", ".join(f"{k} {v}" for k, v in (("task", ctx.task_id), ("flow", ctx.flow_id)) if v)
            # The model by name: the agent file may say another one tomorrow
            logger.info(f"Job '{self.job_id}' started: agent {ctx.agent_id} ({getattr(orchestrator, 'model', '?')}"
                        + (f", num_ctx {self.options['num_ctx']}" if "num_ctx" in self.options else "")
                        + f"), session {ctx.session_id}" + (f", {origin}" if origin else ""))
            stream = orchestrator.run_turn_stream(
                turn_index=turn_index, messages=messages
            )
            return_payload, telemetry = self._consume(stream)
            return self._complete(return_payload, telemetry)
        except asyncio.CancelledError:
            logger.info(f"Job '{self.job_id}' stopped (cancelled).")
            self._close_turn(JOB_CANCELLED)
            raise
        except Exception as err:
            if self.cancel_event.is_set():
                # The error is the cancellation's consequence, e.g. an aborted tool
                self._close_turn(JOB_CANCELLED)
                raise JobCancelled(f"Job {self.job_id} cancelled.") from err
            self._fail(err)
            raise
        finally:
            self.db.close()

    def _record_start(self) -> None:
        self.job_record = self.db.get(AgentJob, self.job_id)
        if self.job_record is None:
            self.job_record = AgentJob(
                id=self.job_id, session_id=self.ctx.session_id, agent_id=self.ctx.agent_id, status=JOB_STARTED
            )
            self.db.add(self.job_record)
        else:
            self.job_record.status = JOB_STARTED
        self.job_record.pid = os.getpid()
        self.db.commit()

    def _start_turn(self) -> tuple[int, list[dict[str, Any]]]:
        """Saves the prompt and a running assistant message; returns the
        turn index and the messages the model gets."""
        ctx = self.ctx
        turn_index = get_next_turn_index(self.db, ctx.session_id)
        user_message: dict[str, Any] = {"role": "user", "content": ctx.prompt}
        if ctx.images:
            user_message["images"] = ctx.images
        notices: list[str] = []
        if ctx.task_id or ctx.flow_exec_id:
            # A task's prompt carries its inputs: form values, files, mails,
            # other steps' results
            self.external_seen.add("the task's data")
        if ctx.isolated:
            messages = [user_message]
        else:
            history = self._history()
            self.history_report = session_history.history_report(
                history, session_history.turn_count(self.db, ctx.session_id))
            messages = [*history, user_message]
            if external_results(messages):
                self.external_seen.add("an earlier turn")
            note = self._older_turns_note(messages[:-1])
            if note:
                # Only in what the model gets; the saved prompt stays the user's
                user_message["content"] = f"{note}\n\n{ctx.prompt}"
            # News from outside the turns (a flow the agent started has
            # stopped): system information before the prompt for the model,
            # a notice in the turn for the user (and in later turns' history)
            notices = session_notices.take(self.db, ctx.session_id)
            if notices:
                user_message["content"] = f"{session_notices.as_system_info(notices)}\n\n{user_message['content']}"

        self.turn_id = save_user_prompt_turn(
            db=self.db, session_id=ctx.session_id, turn_index=turn_index, prompt=ctx.prompt
        )
        ids = {"job_id": self.job_id, "agent_id": ctx.agent_id, "flow_id": ctx.flow_id,
               "flow_exec_id": ctx.flow_exec_id}
        self.message_id = start_assistant_message(
            self.db, self.turn_id, telemetry={key: value for key, value in ids.items() if value}
        )
        if notices:
            for text in notices:
                self.sequencer.add_step({"type": "notice", "status": "info", "content": text})
            self._save_steps()
            self._publish_steps()
        return turn_index, messages

    def _history(self) -> list[dict[str, Any]]:
        """The last VAF_HISTORY_TURNS to twice as many turns (a window that
        moves in steps, for Ollama's cache), whole while they fit in
        VAF_HISTORY_CONTEXT_SHARE of the agent's context; beyond that older
        tool results become outlines (the session_history tools have them in
        full)."""
        history = model_history(get_ui_session_history(self.db, session_id=self.ctx.session_id, max_turns=None))
        history = session_history.window(history, settings.HISTORY_TURNS)
        return session_history.fit_history(history, self._num_ctx(), settings.HISTORY_CONTEXT_SHARE,
                                           settled=settings.HISTORY_TURNS)

    def _num_ctx(self) -> int | None:
        """The agent's context (num_ctx), None when its file sets none."""
        try:
            return agent_loader.load_from_file(self.ctx.agent_file_path).options.num_ctx
        except Exception:  # the agent file is read again (and reported) when the orchestrator is created
            return None

    def _older_turns_note(self, history: list[dict[str, Any]]) -> str | None:
        """Tells the model about turns it does not see, if it can look them up."""
        shown = len({m.get("turn_id") for m in history})
        total = session_history.turn_count(self.db, self.ctx.session_id)
        if total <= shown:
            return None
        try:
            tools = resolve_tools(agent_loader.load_from_file(self.ctx.agent_file_path).tools) or []
        except Exception:  # the agent file is read again (and reported) when the orchestrator is created
            return None
        if not any(getattr(tool, "tool_name", "") == "session_history_search" for tool in tools):
            return None
        return session_history.older_turns_note(total, shown)

    def _create_orchestrator(self) -> Any:
        ctx = self.ctx
        tool_context: dict[str, Any] = {
            "_work_dir": ctx.project.workbench_dir,
            "_project": ctx.project,
            "_session_id": ctx.session_id,
            "_agent_id": ctx.agent_id,
            "_job_id": self.job_id,
            "_flow_exec_id": ctx.flow_exec_id,
            # The agent's context, for tools that size what they return (read_file)
            "_num_ctx": self._num_ctx() or session_history.UNSET_CONTEXT,
            # The loop the flow runs live on (tools run in this worker thread)
            EVENT_LOOP_KEY: self.loop,
            # Stops an async tool's work on that loop, e.g. a sub-agent
            CANCEL_EVENT_KEY: self.cancel_event,
            TOOL_LOG_KEY: make_tool_logger(ctx.project.db_path, {
                "session_id": ctx.session_id,
                "job_id": self.job_id,
                "agent_id": ctx.agent_id,
                "flow_exec_id": ctx.flow_exec_id,
            }),
            # A sub-agent asks in its parent job, where the user watches
            APPROVE_KEY: ctx.approve or self.approve,
            EXTERNAL_SEEN_KEY: self.external_seen,
        }
        factory = AgentFactory(project_dir=Path(ctx.project.path))
        return factory.create_from_file(
            agent_file_path=ctx.agent_file_path,
            tool_context=tool_context,
            response_format=ctx.response_format,
            job_id=self.job_id,
            agent_id=ctx.agent_id,
            task_id=ctx.task_id,
            flow_id=ctx.flow_id,
            allow_cloud=cloud_allowed(ctx.project.get_env(CLOUD_SETTING)),
        )

    def _consume(self, stream: Any) -> tuple[Any, Any]:
        """Streams the orchestrator's events until it returns (payload, telemetry)."""
        while True:
            if self.cancel_event.is_set():
                raise JobCancelled(f"Job {self.job_id} was cancelled during streaming.")
            try:
                event = next(stream)
            except StopIteration as stop:
                return stop.value if stop.value else (None, None)
            active_steps = self.sequencer.consume(event)
            if len(self.sequencer.steps) != self._saved_count:
                # A finished step (tool call, thinking block): saved now, not only when the turn ends
                self._save_steps()
            self._publish(StreamUpdateEvent(steps=active_steps))

    def _complete(self, return_payload: Any, telemetry: Any) -> Any:
        result = final_result(return_payload)
        final_steps = self.sequencer.finalize()
        if telemetry is not None:
            if self.ctx.flow_exec_id:
                # Set here rather than in the orchestrator: the flow run id is
                # pure tracing metadata the orchestrator does not need to know.
                telemetry.flow_exec_id = self.ctx.flow_exec_id
            if hasattr(telemetry, "options"):
                telemetry.options = self.options
            if self.system_prompt and hasattr(telemetry, "system_prompt"):
                telemetry.system_prompt = self.system_prompt
            if self.history_report and hasattr(telemetry, "history"):
                telemetry.history = self.history_report
            self.sequencer.set_telemetry(telemetry)
            self.ctx.telemetry = telemetry
        complete_turn_history(
            db=self.db, turn_id=self.turn_id, final_steps=final_steps, telemetry=telemetry,
            message_id=self.message_id,
        )
        self.job_record.status = JOB_COMPLETED
        self.job_record.result = result
        self.db.commit()
        tool_calls = sum(1 for step in final_steps if step.get("type") == "tool")
        logger.info(f"Job '{self.job_id}' completed in {time.monotonic() - self._started:.1f} s "
                    f"({tool_calls} tool calls).")
        # Stored before it is published: /jobs/{id}/stream relies on that order
        self._publish(StopEvent(telemetry=TurnTelemetrySummary(
            project=self.ctx.project.slug,
            status=JOB_COMPLETED,
            payload=result,
            steps=final_steps,
            metrics=telemetry.model_dump() if telemetry is not None else None,
        )))
        return result

    def _fail(self, err: Exception) -> None:
        explained = explain_error(err)
        if explained:  # a setup problem, not a bug: no traceback
            logger.error(f"Job '{self.job_id}' failed: {explained}")
        else:
            logger.exception(f"Job '{self.job_id}' failed: {err}")
        message = explained or str(err)
        self._close_turn(JOB_ERROR, message)
        try:
            self.db.rollback()
            if self.job_record is not None:
                self.job_record.status = JOB_ERROR
                self.job_record.error_message = message
                self.db.commit()
        except Exception as db_err:
            logger.error(f"Could not record the error of job '{self.job_id}': {db_err}")
        self._publish(ErrorEvent(message=message))
        self._publish(StopEvent())

    # --- history and stream -------------------------------------------------

    def _publish(self, event: Any) -> None:
        # A stopped job's thread may finish its step after the loop is gone
        # (a `vaf` run that ended): then nobody listens any more
        try:
            self.loop.call_soon_threadsafe(broadcaster.publish_nowait, self.job_id, event)
        except RuntimeError:
            pass

    def _publish_steps(self) -> None:
        self._publish(StreamUpdateEvent(steps=self.sequencer.get_active_steps()))

    def _save_steps(self) -> None:
        if self.message_id is None:
            return
        try:
            save_partial_steps(self.db, self.message_id, self.sequencer.steps)
            self._saved_count = len(self.sequencer.steps)
        except Exception as save_err:
            self.db.rollback()
            logger.error(f"Could not save the steps of job '{self.job_id}' so far: {save_err}")

    def _close_turn(self, status: str, error: str | None = None) -> None:
        if self.message_id is None:
            return
        try:
            self.db.rollback()
            close_partial_turn(self.db, self.message_id, self.sequencer.finalize(), status, error)
        except Exception as close_err:
            logger.error(f"Could not close the turn of job '{self.job_id}' as {status}: {close_err}")

    # --- approvals ----------------------------------------------------------

    def approve(self, tool_name: str, args: dict[str, Any], reason: str | None = None) -> ApprovalDecision:
        """Called by the ToolExecutor (in this worker thread) before a
        sensitive tool runs: shows the call as an approval step and waits
        for the decision, the job's cancellation or a timeout. The step
        stays in the turn's history as a record."""
        if approval_registry.decider is not None:
            # No UI in this process (CLI): terminal prompt or rejection
            decision = approval_registry.decider(tool_name, args, reason)
            self._add_approval_step(f"cli-{self.job_id}", tool_name, args, decision.status, decision.comment, reason)
            logger.info(f"Approval for '{tool_name}' decided without UI: {decision.status}.")
            return decision

        pending = approval_registry.register(self.job_id, tool_name, args, reason)
        self._waiting_changed()
        step = self._add_approval_step(pending.approval_id, tool_name, args, "pending", None, reason)
        logger.info(f"Job '{self.job_id}' waits for approval of '{tool_name}' ({pending.approval_id}).")

        deadline = time.monotonic() + settings.APPROVAL_TIMEOUT_SECONDS
        decision: ApprovalDecision | None = None
        while decision is None:
            if pending.event.wait(0.5):
                decision = pending.decision
            elif self.cancel_event.is_set():
                decision = ApprovalDecision(approved=False, status="cancelled")
            elif time.monotonic() > deadline:
                decision = ApprovalDecision(approved=False, status="expired")
        approval_registry.remove(pending.approval_id)
        self._waiting_changed()

        step["status"] = decision.status
        step["comment"] = decision.comment
        self._publish_steps()
        self._save_steps()
        logger.info(f"Approval {pending.approval_id} for '{tool_name}': {decision.status}.")
        return decision

    def _waiting_changed(self) -> None:
        project_events.publish_from_thread(self.loop, self.ctx.project.id, ProjectEvent(kind="waiting_changed"))

    def _add_approval_step(
        self, approval_id: str, tool_name: str, args: dict[str, Any], status: str, comment: str | None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        step: dict[str, Any] = {
            "type": "approval", "approval_id": approval_id, "job_id": self.job_id,
            "tool": tool_name, "args": args, "status": status, "comment": comment,
        }
        if reason:
            step["reason"] = reason
        self.sequencer.add_step(step)
        self._publish_steps()
        self._save_steps()
        return step


def record_system_prompts(project: Any) -> bool:
    """The project keeps each turn's system prompt (run records show it);
    off by default: with preloaded skills it is thousands of tokens a turn."""
    return str(project.get_env("RECORD_SYSTEM_PROMPTS") or "").strip().lower() in ("true", "1", "yes", "on")


def external_results(messages: list[dict[str, Any]]) -> bool:
    """Whether the history holds a result of a tool that brings outside
    content: it is in the model's context again this turn."""
    tools = get_all_tools_map()
    return any(
        step.get("type") == "tool" and getattr(tools.get(str(step.get("name"))), "external_content", False)
        for message in messages for step in (message.get("steps") or [])
    )


def _record_cancelled(job_ctx: JobContext) -> None:
    """Marks the job cancelled right away; the thread may still finish its
    current step (an Ollama call or tool cannot be interrupted)."""
    db = get_session_by_path(job_ctx.project.db_path)
    try:
        job_record = db.get(AgentJob, job_ctx.job_id)
        if job_record is not None and job_record.status not in FINAL_JOB_STATUSES:
            job_record.status = JOB_CANCELLED
            db.commit()
    except Exception as err:
        logger.error(f"Could not record the cancellation of job '{job_ctx.job_id}': {err}")
    finally:
        db.close()


async def run_agent_worker(job_ctx: JobContext) -> Any:
    """Runs the job and returns its result. Raises the job's error, and
    asyncio.CancelledError when it was cancelled."""
    job_id = job_ctx.job_id
    current_task = asyncio.current_task()
    if current_task:
        RUNNING_TASKS[job_id] = current_task

    cancel_event = threading.Event()
    run = AgentJobRun(job_ctx, asyncio.get_running_loop(), cancel_event)
    try:
        if job_ctx.nested:
            # A sub-agent runs in its caller's slot (its caller only waits)
            return await job_slots.run_in_thread(run.execute)
        queued = QueuedJob(job_id=job_id, session_id=job_ctx.session_id, agent_id=job_ctx.agent_id,
                           db_path=str(job_ctx.project.db_path))
        async with job_slots.slot(queued, on_wait=lambda position, running: _publish_waiting(
                job_id, position, running)):
            return await job_slots.run_in_thread(run.execute)
    except asyncio.CancelledError:
        # The thread cannot be stopped from outside: it stops at its next step
        cancel_event.set()
        logger.warning(f"Cancellation requested for job '{job_id}'.")
        _record_cancelled(job_ctx)
        await broadcaster.publish(job_id, StopEvent(reason=JOB_CANCELLED))
        raise
    finally:
        RUNNING_TASKS.pop(job_id, None)


def _publish_waiting(job_id: str, position: int, running: int) -> None:
    """The waiting job's stream says why nothing happens yet; its first
    step replaces the notice."""
    notice = {"type": "notice", "status": "queued", "content": waiting_text(position, running)}
    broadcaster.publish_nowait(job_id, StreamUpdateEvent(steps=[notice]))


async def run_in_background(job_ctx: JobContext) -> None:
    """For POST /jobs/run: the job records its errors itself (status,
    history, log, stream), so they are not raised again into the server,
    which would log the same traceback a second time."""
    try:
        await run_agent_worker(job_ctx)
    except asyncio.CancelledError:
        pass
    except Exception:
        pass
