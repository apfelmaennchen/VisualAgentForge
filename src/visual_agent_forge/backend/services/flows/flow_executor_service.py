"""
Visual Agent Forge - Flow Execution Engine
===========================================
Orchestrates sequential flow step executions with isolated history contexts.
Supports step pause, resume, cancel, step restart, human-in-the-loop auto-pause,
agent jobs, and script executions delegated to ScriptExecService with persistent DB tracking.

License:        SPDX-License-Identifier: MIT
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
Review Status:  Heavily human reviewed and refactored
AI Provenance:  AI-Assisted
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import uuid4

from jinja2.sandbox import SandboxedEnvironment
from sqlalchemy.orm import Session

from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.core.flow_loader import FlowLoader
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import (
    JobExecutionFactory,
)
from visual_agent_forge.backend.models import AgentJob
from visual_agent_forge.backend.schemas.flows import (
    FlowConfig,
    FlowStatus,
    FlowStep,
    StepType,
)
from visual_agent_forge.backend.schemas.jobs import JobRequest
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.db_services import (
    get_next_turn_index,
    save_script_turn,
)
from visual_agent_forge.backend.services.flows.script_execution_service import (
    ScriptExecService,
)
from visual_agent_forge.backend.services.flows.variable_resolver import VariableResolver
from visual_agent_forge.backend.services.job_service import run_agent_worker


class JobCancelledException(Exception):
    """Raised when an individual worker job or script execution is canceled or aborted."""

    def __init__(self, job_id: str, message: str = "Job was cancelled"):
        self.job_id = job_id
        super().__init__(message)


def _safe_serialize_to_string(value: Any) -> str:
    """
    Executes automatically during Jinja rendering to ensure non-string values
    (lists, dicts) are serialized to JSON, while keeping strings intact.
    Safely handles non-serializable objects (sets, custom types) via default=str fallback.
    """
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        try:
            return json.dumps(value, default=str)
        except (TypeError, ValueError):
            return str(value)
    return str(value)


@dataclass
class FlowExecutionTracker:
    """
    In-memory control handle and state tracker for an active or paused flow execution.
    Can be rebuilt from database state at any time. Lazy-initializes asyncio.Event
    primitives on the active event loop to prevent cross-loop RuntimeError crashes.
    """

    flow_id: str
    session_id: str
    execution_id: str = field(default_factory=lambda: f"exec-{uuid4().hex[:10]}")
    status: FlowStatus = FlowStatus.IDLE
    current_step_index: int = 0
    auto_pause_after_step: bool = False

    step_results: dict[str, Any] = field(default_factory=dict)
    step_job_ids: dict[str, str] = field(default_factory=dict)
    initial_inputs: dict[str, Any] = field(default_factory=dict)
    error: str | None = None

    _pause_event: asyncio.Event | None = field(default=None, repr=False, init=False)
    _cancel_event: asyncio.Event | None = field(default=None, repr=False, init=False)

    @property
    def pause_event(self) -> asyncio.Event:
        """Lazily binds pause event to the current running event loop."""
        if self._pause_event is None:
            self._pause_event = asyncio.Event()

        event = self._pause_event
        assert event is not None
        return event

    @property
    def cancel_event(self) -> asyncio.Event:
        """Lazily binds cancel event to the current running event loop."""
        if self._cancel_event is None:
            self._cancel_event = asyncio.Event()
        event = self._cancel_event
        assert event is not None
        return event

    def request_pause(self) -> None:
        """Schedules execution to pause before starting the next step."""
        self.pause_event.set()

    def request_resume(self) -> None:
        """Resumes a paused execution and clears pause signal flags."""
        if self._pause_event is not None:
            self._pause_event.clear()
        if self.status == FlowStatus.PAUSED:
            self.status = FlowStatus.RUNNING

    def request_cancel(self) -> None:
        """Triggers flow cancellation."""
        self.cancel_event.set()
        self.status = FlowStatus.CANCELLED

    def clear_signals(self) -> None:
        """Clears pause and cancel signal events."""
        if self._pause_event is not None:
            self._pause_event.clear()
        if self._cancel_event is not None:
            self._cancel_event.clear()

    @property
    def is_paused(self) -> bool:
        """Returns True if a pause signal has been set."""
        return self._pause_event.is_set() if self._pause_event else False

    @property
    def is_cancelled(self) -> bool:
        """Returns True if a cancel signal has been set."""
        return self._cancel_event.is_set() if self._cancel_event else False


class FlowExecutor:
    """
    Executes flow steps sequentially with explicit variable passing.
    Delegates script execution steps to ScriptExecService and persists outputs in SQLite.
    """

    def __init__(
        self,
        flow_loader: FlowLoader | None = None,
        job_factory: JobExecutionFactory | None = None,
        script_exec_service: ScriptExecService | None = None,
        variable_resolver: VariableResolver | None = None,
    ) -> None:
        self.flow_loader = flow_loader or FlowLoader()
        self.job_factory = job_factory or JobExecutionFactory()
        self.script_exec_service = script_exec_service or ScriptExecService()
        self.variable_resolver = variable_resolver or VariableResolver()

        # Secure SandboxedEnvironment with explicitly bound tojson filter
        self.sandboxed_jinja_env = SandboxedEnvironment()
        self.sandboxed_jinja_env.filters["tojson"] = _safe_serialize_to_string

    async def execute_flow(
        self,
        flow_id: str,
        session_id: str,
        project: ProjectContext,
        flow_inputs: dict[str, Any] | None = None,
        tracker: FlowExecutionTracker | None = None,
        auto_pause_after_step: bool = False,
        step_callback: Callable[[str, int, int, Any, str, str | None], None]
        | None = None,
        db_session: Session | None = None,
    ) -> dict[str, Any]:
        """Runs or resumes a flow execution loop."""
        project_dir = Path(project.path)
        flow_config: FlowConfig = self.flow_loader.load_flow(flow_id, project_dir)
        total_steps = len(flow_config.steps)

        if tracker is None:
            tracker = FlowExecutionTracker(
                flow_id=flow_id,
                session_id=session_id,
                auto_pause_after_step=auto_pause_after_step,
                initial_inputs=flow_inputs or {},
                current_step_index=0,
            )
        else:
            tracker.clear_signals()

        if tracker.current_step_index >= total_steps:
            tracker.current_step_index = 0

        tracker.auto_pause_after_step = auto_pause_after_step
        tracker.status = FlowStatus.RUNNING

        for idx in range(tracker.current_step_index, total_steps):
            step_key = getattr(flow_config.steps[idx], "id", None) or f"step_{idx + 1}"
            tracker.step_results.pop(step_key, None)
            tracker.step_job_ids.pop(step_key, None)

        # Utilize caller's db_session if supplied, otherwise open a single persistent session context
        db_path: str | Path = project.get("db_path")
        owned_session: Session | None = None

        if db_session is not None:
            active_db = db_session
        elif db_path:
            owned_session = get_session_by_path(db_path)
            active_db = owned_session
        else:
            active_db = None

        try:
            while tracker.current_step_index < total_steps:
                if tracker.is_cancelled or tracker.status == FlowStatus.CANCELLED:
                    tracker.status = FlowStatus.CANCELLED
                    return self._build_execution_summary(tracker, flow_config)

                if tracker.is_paused:
                    tracker.status = FlowStatus.PAUSED
                    return self._build_execution_summary(tracker, flow_config)

                index = tracker.current_step_index
                step = flow_config.steps[index]
                step_key = getattr(step, "id", None) or f"step_{index + 1}"

                job_id = f"flow-job-{uuid4().hex[:10]}"
                tracker.step_job_ids[step_key] = job_id

                if step_callback:
                    step_callback(
                        step_key, index, total_steps, None, "starting", job_id
                    )

                try:
                    resolved_inputs = self._resolve_step_inputs(step, tracker)
                    step_type = getattr(step, "type", StepType.AGENT)

                    if step_type == StepType.SCRIPT:
                        script_name = getattr(step, "script", None)
                        if not script_name:
                            raise ValueError(
                                f"Script step '{step_key}' is missing required 'script' field."
                            )

                        # 1. Execute script block in isolated environment
                        step_result = (
                            await self.script_exec_service.execute_script_step(
                                job_id=job_id,
                                script_name=script_name,
                                project_dir=project_dir,
                                task_inputs=resolved_inputs,
                                execution_mode=getattr(step, "execution_mode", "auto"),
                                inline_scripts=getattr(
                                    flow_config, "inline_scripts", {}
                                ),
                                timeout=getattr(step, "timeout", None),
                            )
                        )

                        # 2. Persist execution results directly to DB session history with role="script"
                        if active_db:
                            self._persist_script_step_turn(
                                db=active_db,
                                session_id=session_id,
                                script_name=script_name,
                                output=step_result,
                                resolved_inputs=resolved_inputs,
                            )

                    elif step_type == StepType.AGENT:
                        step_result = await self._execute_agent_step(
                            db=active_db,
                            job_id=job_id,
                            step=step,
                            session_id=session_id,
                            project=project,
                            task_inputs=resolved_inputs,
                            isolated=True,
                        )
                    elif step_type == StepType.CONDITION:
                        raise NotImplementedError(
                            "Step type 'condition' is not yet implemented."
                        )
                    elif step_type == StepType.LOOP:
                        raise NotImplementedError(
                            "Step type 'loop' is not yet implemented."
                        )
                    else:
                        raise ValueError(f"Unsupported step type: {step_type}")

                    tracker.step_results[step_key] = step_result

                    if step_callback:
                        step_callback(
                            step_key,
                            index,
                            total_steps,
                            step_result,
                            "step_completed",
                            job_id,
                        )

                    tracker.current_step_index += 1

                except (JobCancelledException, asyncio.CancelledError) as exc:
                    tracker.status = FlowStatus.PAUSED
                    tracker.error = (
                        f"Step '{step_key}' (Job {job_id}) was cancelled/paused ({exc}). "
                        f"Flow paused at step {index + 1}."
                    )

                    if step_callback:
                        step_callback(
                            step_key, index, total_steps, None, "paused", job_id
                        )

                    return self._build_execution_summary(tracker, flow_config)

                except Exception as exc:
                    tracker.status = FlowStatus.FAILED
                    tracker.error = str(exc)
                    if step_callback:
                        step_callback(
                            step_key, index, total_steps, None, "failed", job_id
                        )
                    return self._build_execution_summary(tracker, flow_config)

                if (
                    tracker.auto_pause_after_step
                    and tracker.current_step_index < total_steps
                ):
                    tracker.status = FlowStatus.PAUSED
                    return self._build_execution_summary(tracker, flow_config)

            tracker.status = FlowStatus.COMPLETED
            return self._build_execution_summary(tracker, flow_config)

        finally:
            if owned_session is not None:
                owned_session.close()

    async def _execute_agent_step(
        self,
        db: Session | None,
        job_id: str,
        step: FlowStep,
        session_id: str,
        project: dict[str, Any],
        task_inputs: dict[str, Any],
        isolated: bool = True,
    ) -> Any:
        project_dir = Path(project["project_dir"])

        req = JobRequest(
            session_id=session_id,
            agent_id=step.agent_id,
            task_id=step.task_id,
            task_inputs=task_inputs,
        )
        job_ctx = self.job_factory.resolve_job(req, project_dir)

        rendered_prompt = job_ctx.prompt
        if rendered_prompt:
            template = self.sandboxed_jinja_env.from_string(rendered_prompt)
            rendered_prompt = template.render(**task_inputs)

        if db:
            self._create_job_record(db, job_id, session_id, job_ctx.agent_id)

        try:
            step_result = await run_agent_worker(
                job_id=job_id,
                agent_id=job_ctx.agent_id,
                prompt=rendered_prompt,
                session_id=session_id,
                project=project,
                response_format=job_ctx.response_format,
                isolated=isolated,
            )
            return step_result
        except asyncio.CancelledError as exc:
            raise JobCancelledException(
                job_id=job_id,
                message=f"Job {job_id} cancelled during worker execution.",
            ) from exc

    def _persist_script_step_turn(
        self,
        db: Session,
        session_id: str,
        script_name: str,
        output: Any,
        resolved_inputs: dict[str, Any],
    ) -> None:
        """Persists a completed script step execution to SQLite using role='script'."""
        try:
            turn_idx = get_next_turn_index(db, session_id)
            steps_data = [
                {
                    "type": "script_execution",
                    "script_name": script_name,
                    "inputs": resolved_inputs,
                }
            ]

            output_str = (
                json.dumps(output, ensure_ascii=False)
                if isinstance(output, (dict, list))
                else str(output)
            )

            save_script_turn(
                db=db,
                session_id=session_id,
                turn_index=turn_idx,
                script_name=script_name,
                output=output_str,
                steps_data=steps_data,
            )
            db.commit()
        except Exception as e:
            db.rollback()
            logger.error(
                f"Failed to persist script turn for '{script_name}': {e}", exc_info=True
            )

    def _resolve_step_inputs(
        self, step: FlowStep, tracker: FlowExecutionTracker
    ) -> dict[str, Any]:
        """Prepares dynamic variables dictionary for step inputs via VariableResolver."""
        step_inputs = (
            getattr(step, "inputs", None)
            or getattr(step, "input_mapping", None)
            or getattr(step, "task_inputs", None)
            or {}
        )

        flat_context = self.variable_resolver.build_step_context(
            initial_inputs=tracker.initial_inputs,
            step_results=tracker.step_results,
            step_job_ids=tracker.step_job_ids,
        )

        return self.variable_resolver.resolve_inputs(step_inputs, flat_context)

    def _create_job_record(
        self, db: Session, job_id: str, session_id: str, agent_id: str
    ) -> None:
        """Persists initial AgentJob state in SQLite using active session."""
        try:
            job = AgentJob(
                id=job_id,
                session_id=session_id,
                agent_id=agent_id,
                status="started",
            )
            db.add(job)
            db.commit()
        except Exception as e:
            db.rollback()
            logger.warning(f"Could not save job record {job_id}: {e}")

    def _build_execution_summary(
        self, tracker: FlowExecutionTracker, flow_config: FlowConfig
    ) -> dict[str, Any]:
        """Builds structured summary dictionary matching status API expectations."""
        return {
            "execution_id": tracker.execution_id,
            "flow_id": tracker.flow_id,
            "session_id": tracker.session_id,
            "status": tracker.status.value
            if isinstance(tracker.status, FlowStatus)
            else tracker.status,
            "current_step_index": tracker.current_step_index,
            "total_steps": len(flow_config.steps),
            "inputs": tracker.initial_inputs,
            "outputs": tracker.step_results,
            "step_jobs": tracker.step_job_ids,
            "error": tracker.error,
        }
