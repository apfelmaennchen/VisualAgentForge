"""
Visual Agent Forge - Job Execution Service
==========================================
Central background worker for executing agent turns, managing stream sequencing,
and persisting execution history to SQLite. Bypasses multi-turn history loading
when executed in isolated mode (e.g. for flow steps).

Thread Execution Architecture:
-----------------------------
To maintain UI responsiveness and enable parallel agent execution (e.g. concurrent
chat sessions and multi-step flow loops), synchronous ReAct orchestrator iterations
are offloaded to dedicated OS worker threads via `asyncio.to_thread()`.

Cross-Thread Synchronization:
- `threading.Event()` (cancel_event): Atomically signals cancellation intent from
  the main asyncio loop down to the worker thread without lock contention.
- `asyncio.run_coroutine_threadsafe()`: Dispatches streaming UI updates and event
  bus broadcasts safely from the worker thread back to the main asyncio event loop.

License:        SPDX-License-Identifier: MIT
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
from pathlib import Path
from typing import Any

from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.core.job_broadcaster import broadcaster
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.forge.ollama_agent.agent_factory import AgentFactory
from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import (
    JobContext,
)
from visual_agent_forge.backend.forge.ollama_agent.stream_sequencer import (
    StreamSequencer,
)
from visual_agent_forge.backend.forge.tools.tool_executor import APPROVE_KEY, TOOL_LOG_KEY
from visual_agent_forge.backend.models import AgentJob
from visual_agent_forge.backend.services.approval_service import (
    ApprovalDecision,
    approval_registry,
)
from visual_agent_forge.backend.models.chat import Base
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
from visual_agent_forge.backend.services.tool_call_log import make_tool_logger
from visual_agent_forge.config import settings
from visual_agent_forge.schemas.models import CLOUD_SETTING, cloud_allowed
from visual_agent_forge.schemas.job_stream_event import (
    ErrorEvent,
    StopEvent,
    StreamUpdateEvent,
    TurnTelemetrySummary,
)

# Active background asyncio tasks indexed by their unique job_id
RUNNING_TASKS: dict[str, asyncio.Task[Any]] = {}

# How long a tool call waits for a person's approval before it is refused


async def run_agent_worker(job_ctx: JobContext) -> Any:
    """Executes an agent turn using a pre-validated JobContext payload.

    Offloads blocking LLM inference and SQLite persistence to a dedicated OS
    thread via `asyncio.to_thread()`, preventing event loop starvation during
    concurrent multi-agent tasks or streaming chat turns.

    :param job_ctx: Resolved context payload containing runtime parameters and
        project configuration.
    :return: Final generated output payload (structured JSON dict or text
        content).
    """
    job_id: str = job_ctx.job_id
    current_task: asyncio.Task[Any] | None = asyncio.current_task()
    if current_task:
        RUNNING_TASKS[job_id] = current_task

    loop: asyncio.AbstractEventLoop = asyncio.get_running_loop()

    # Thread-safe cancellation event shared between main asyncio task and worker thread
    cancel_event = threading.Event()

    def _execute() -> Any:
        """Synchronous worker body executed within a background OS thread.

        Handles isolated database connections, ReAct orchestration, and
        streaming event delivery.
        """
        db = get_session_by_path(job_ctx.project.db_path)
        job_record: AgentJob | None = None
        turn_id: int | None = None
        # The turn's assistant message, saved while the turn runs (status
        # running) so its tool calls stay recorded if it is cancelled or fails
        message_id: int | None = None
        sequencer = StreamSequencer()
        saved_count = -1

        def save_steps() -> None:
            nonlocal saved_count
            if message_id is None:
                return
            try:
                save_partial_steps(db, message_id, sequencer.steps)
                saved_count = len(sequencer.steps)
            except Exception as save_err:
                db.rollback()
                logger.error(f"Could not save the steps of job '{job_id}' so far: {save_err}")

        def close_turn(status: str, error: str | None = None) -> None:
            if message_id is None:
                return
            try:
                db.rollback()
                close_partial_turn(db, message_id, sequencer.finalize(), status, error)
            except Exception as close_err:
                logger.error(f"Could not close the turn of job '{job_id}' as {status}: {close_err}")

        try:
            Base.metadata.create_all(bind=db.get_bind())

            # --- 1. PERSIST/UPDATE AGENT JOB RECORD ---
            job_record = db.query(AgentJob).filter(AgentJob.id == job_id).first()
            if not job_record:
                job_record = AgentJob(
                    id=job_id,
                    session_id=job_ctx.session_id,
                    agent_id=job_ctx.agent_id,
                    status="started",
                )
                db.add(job_record)
                db.commit()
            else:
                job_record.status = "started"
                db.commit()

            # --- 2. PREPARE SESSION HISTORY & USER PROMPT ---
            current_turn_index: int = get_next_turn_index(db, job_ctx.session_id)

            user_message: dict[str, Any] = {"role": "user", "content": job_ctx.prompt}
            if getattr(job_ctx, "images", None):
                user_message["images"] = job_ctx.images

            if job_ctx.isolated:
                messages: list[dict[str, Any]] = [user_message]
            else:
                messages = model_history(get_ui_session_history(
                    db, session_id=job_ctx.session_id, max_turns=10
                ))
                messages.append(user_message)

            turn_id = save_user_prompt_turn(
                db=db,
                session_id=job_ctx.session_id,
                turn_index=current_turn_index,
                prompt=job_ctx.prompt,
            )
            message_id = start_assistant_message(db, turn_id, telemetry={
                key: value for key, value in {
                    "job_id": job_id,
                    "agent_id": job_ctx.agent_id,
                    "flow_id": job_ctx.flow_id,
                    "flow_exec_id": job_ctx.flow_exec_id,
                }.items() if value
            })

            # --- 3. INITIALIZE AGENT ORCHESTRATOR WITH TRACING METADATA ---
            tool_context: dict[str, Any] = {
                "_work_dir": job_ctx.project.workbench_dir,
                "_project": job_ctx.project,
                "_session_id": job_ctx.session_id,
                "_agent_id": job_ctx.agent_id,
                "_job_id": job_id,
                "_flow_exec_id": job_ctx.flow_exec_id,
            }
            tool_context[TOOL_LOG_KEY] = make_tool_logger(job_ctx.project.db_path, {
                "session_id": job_ctx.session_id,
                "job_id": job_id,
                "agent_id": job_ctx.agent_id,
                "flow_exec_id": job_ctx.flow_exec_id,
            })

            def publish_steps() -> None:
                asyncio.run_coroutine_threadsafe(
                    broadcaster.publish(job_id, StreamUpdateEvent(steps=sequencer.get_active_steps())),
                    loop,
                )

            def approve(tool_name: str, args: dict[str, Any]) -> ApprovalDecision:
                """Called by the ToolExecutor (in this worker thread) before a
                sensitive tool runs: shows the call as an approval step and
                waits for the decision, the job's cancellation or a timeout.
                The step stays in the turn's history as a record."""
                if approval_registry.decider is not None:
                    # No UI in this process (CLI): terminal prompt or rejection
                    decision = approval_registry.decider(tool_name, args)
                    sequencer.add_step({
                        "type": "approval", "approval_id": f"cli-{job_id}", "job_id": job_id,
                        "tool": tool_name, "args": args, "status": decision.status,
                        "comment": decision.comment,
                    })
                    publish_steps()
                    save_steps()
                    logger.info(f"Approval for '{tool_name}' decided without UI: {decision.status}.")
                    return decision
                pending = approval_registry.register(job_id, tool_name, args)
                step: dict[str, Any] = {
                    "type": "approval",
                    "approval_id": pending.approval_id,
                    "job_id": job_id,
                    "tool": tool_name,
                    "args": args,
                    "status": "pending",
                    "comment": None,
                }
                sequencer.add_step(step)
                publish_steps()
                save_steps()
                logger.info(f"Job '{job_id}' waits for approval of '{tool_name}' ({pending.approval_id}).")

                deadline = time.monotonic() + settings.APPROVAL_TIMEOUT_SECONDS
                decision: ApprovalDecision | None = None
                while decision is None:
                    if pending.event.wait(0.5):
                        decision = pending.decision
                    elif cancel_event.is_set():
                        decision = ApprovalDecision(approved=False, status="cancelled")
                    elif time.monotonic() > deadline:
                        decision = ApprovalDecision(approved=False, status="expired")
                approval_registry.remove(pending.approval_id)

                step["status"] = decision.status
                step["comment"] = decision.comment
                publish_steps()
                save_steps()
                logger.info(f"Approval {pending.approval_id} for '{tool_name}': {decision.status}.")
                return decision

            tool_context[APPROVE_KEY] = job_ctx.approve or approve

            factory = AgentFactory(project_dir=Path(job_ctx.project.path))
            orchestrator = factory.create_from_file(
                agent_file_path=job_ctx.agent_file_path,
                tool_context=tool_context,
                response_format=job_ctx.response_format,
                job_id=job_id,
                agent_id=job_ctx.agent_id,
                task_id=job_ctx.task_id,
                flow_id=job_ctx.flow_id,
                allow_cloud=cloud_allowed(job_ctx.project.get_env(CLOUD_SETTING)),
            )

            # --- 4. STREAM EXECUTION LOOP ---
            stream_gen = orchestrator.run_turn_stream(
                turn_index=current_turn_index,
                messages=messages,
                return_mode="history_only",
            )

            return_payload: Any = None
            turn_telemetry: Any = None

            while True:
                # Check for asynchronous cancellation requests signaled by main loop
                if cancel_event.is_set():
                    raise asyncio.CancelledError(
                        f"Job {job_id} was cancelled during streaming."
                    )

                try:
                    event = next(stream_gen)
                    active_steps = sequencer.consume(event)
                    if len(sequencer.steps) != saved_count:
                        # A finished step (tool call, thinking block): saved
                        # now, not only when the turn ends
                        save_steps()

                    # Safely schedule WebSocket broadcast onto main event loop from thread
                    asyncio.run_coroutine_threadsafe(
                        broadcaster.publish(
                            job_id,
                            StreamUpdateEvent(steps=active_steps),
                        ),
                        loop,
                    )

                except StopIteration as stop_event:
                    # Capture final generator return tuple (payload, telemetry)
                    if stop_event.value:
                        return_payload, turn_telemetry = stop_event.value
                    break

            # --- 5. PARSE & STRUCTURE FINAL RESULT ---
            final_result: Any = None
            if isinstance(return_payload, list) and len(return_payload) > 0:
                last_msg = return_payload[-1]
                raw_content = (
                    last_msg.get("content")
                    if isinstance(last_msg, dict)
                    else getattr(last_msg, "content", None)
                )

                if isinstance(raw_content, (dict, list)):
                    final_result = raw_content
                elif isinstance(raw_content, str):
                    try:
                        final_result = json.loads(raw_content)
                    except json.JSONDecodeError:
                        final_result = raw_content
            else:
                final_result = return_payload

            # --- 6. FINALIZE SEQUENCER & UPDATE DATABASE ---
            final_steps = sequencer.finalize()
            if turn_telemetry is not None and job_ctx.flow_exec_id:
                # Set here rather than in the orchestrator: the flow run id is
                # pure tracing metadata the orchestrator does not need to know.
                turn_telemetry.flow_exec_id = job_ctx.flow_exec_id
            if turn_telemetry:
                sequencer.set_telemetry(turn_telemetry)

            if turn_id:
                complete_turn_history(
                    db=db,
                    turn_id=turn_id,
                    final_steps=final_steps,
                    telemetry=turn_telemetry,
                    message_id=message_id,
                )

            if job_record:
                job_record.status = "completed"
                job_record.result = final_result
                db.commit()

            telemetry_data: dict[str, Any] | None = (
                turn_telemetry.model_dump()
                if hasattr(turn_telemetry, "model_dump")
                else turn_telemetry
            )

            # Broadcast completion event to listeners
            asyncio.run_coroutine_threadsafe(
                broadcaster.publish(
                    job_id,
                    StopEvent(
                        telemetry=TurnTelemetrySummary(
                            project=job_ctx.project.slug,
                            status="completed",
                            payload=final_result,
                            steps=final_steps,
                            metrics=telemetry_data,
                        )
                    ),
                ),
                loop,
            )

            return final_result

        except asyncio.CancelledError:
            logger.info(
                f"[WORKER THREAD CANCELLED] Aborting job thread execution for '{job_id}'."
            )
            close_turn("cancelled")
            raise

        except Exception as e:
            if cancel_event.is_set():
                close_turn("cancelled")
                raise asyncio.CancelledError(f"Job {job_id} cancelled.")

            logger.exception(
                f"[WORKER EXCEPTION] Unhandled error executing background job '{job_id}': {e}"
            )

            close_turn("error", str(e))
            try:
                db.rollback()
                if job_record:
                    job_record.status = "error"
                    job_record.error_message = str(e)
                    db.commit()
            except Exception as db_err:
                logger.error(
                    f"[WORKER ERROR] Failed to record error status for job '{job_id}': {db_err}"
                )

            asyncio.run_coroutine_threadsafe(
                broadcaster.publish(job_id, ErrorEvent(message=str(e))),
                loop,
            )
            asyncio.run_coroutine_threadsafe(
                broadcaster.publish(job_id, StopEvent()),
                loop,
            )
            raise e

        finally:
            db.close()

    try:
        # Offload execution to thread pool; non-blocking for asyncio event loop
        return await asyncio.to_thread(_execute)

    except asyncio.CancelledError:
        # Trigger thread-safe flag to interrupt active stream iteration inside worker thread
        cancel_event.set()
        logger.warning(
            f"[WORKER CANCELLED] Cancellation requested for Job '{job_id}'."
        )

        db_path = job_ctx.project.db_path
        if db_path:
            db = get_session_by_path(db_path)
            try:
                job_record = db.query(AgentJob).filter(AgentJob.id == job_id).first()
                if job_record and job_record.status not in (
                    "completed",
                    "error",
                    "cancelled",
                ):
                    job_record.status = "cancelled"
                    db.commit()
            except Exception as cancel_err:
                logger.error(
                    f"[WORKER ERROR] Failed to persist cancellation state for '{job_id}': {cancel_err}"
                )
            finally:
                db.close()

        await broadcaster.publish(job_id, StopEvent(reason="cancelled"))
        raise

    finally:
        RUNNING_TASKS.pop(job_id, None)