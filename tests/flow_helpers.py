"""Shared helpers for flow engine tests (no Ollama, no real scripts)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.flows.flow_executor_service import (
    FlowExecutorService,
)
from visual_agent_forge.backend.services.flows.step_handlers import BaseStepHandler
from visual_agent_forge.schemas.flow_runs import FlowRunState, StepRunState
from visual_agent_forge.schemas.flows import FlowConfig, StepType


def make_project(tmp_path: Path) -> ProjectContext:
    return ProjectContext(
        id="p1",
        name="Test",
        slug="test",
        path=tmp_path,
        db_path=tmp_path / "project.db",
        workbench_dir=tmp_path / "workbench",
        knowledge_dir=tmp_path / "knowledge",
        skills_dir=tmp_path / "skills",
        agents_dir=tmp_path / "agents",
        tasks_dir=tmp_path / "tasks",
        flows_dir=tmp_path / "flows",
    )


class EchoHandler(BaseStepHandler):
    """Returns its resolved inputs; fails if inputs contain fail=True;
    blocks on `gate` (if set) to test pause/cancel."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.gate: asyncio.Event | None = None
        self.fail_paths: set[str] = set()

    async def execute(self, step, step_index, context, resolved_inputs):
        path = context.path_for(step.id)
        self.calls.append((path, resolved_inputs))
        if self.gate is not None:
            await self.gate.wait()
        if path in self.fail_paths:
            raise RuntimeError(f"boom in {path}")
        return {"step": step.id, **resolved_inputs}


class RecordingListener:
    def __init__(self) -> None:
        self.step_events: list[tuple[str, str]] = []
        self.run_events: list[str] = []

    async def on_step(self, run: FlowRunState, step: StepRunState) -> None:
        self.step_events.append((step.path, step.status.value))

    async def on_run(self, run: FlowRunState) -> None:
        self.run_events.append(run.status.value)


def make_executor() -> tuple[FlowExecutorService, EchoHandler]:
    executor = FlowExecutorService()
    echo = EchoHandler()
    executor.register_custom_handler(StepType.AGENT, echo)
    executor.register_custom_handler(StepType.SCRIPT, echo)
    return executor, echo


def make_run(flow: FlowConfig, inputs: dict[str, Any] | None = None) -> FlowRunState:
    return FlowRunState(
        execution_id="run-1",
        flow_id=flow.id,
        session_id="sess",
        inputs=inputs or {},
    )


def flow(*steps: dict[str, Any]) -> FlowConfig:
    return FlowConfig.model_validate({"id": "f", "name": "F", "steps": list(steps)})


def agent(step_id: str, **inputs: Any) -> dict[str, Any]:
    return {"id": step_id, "type": "agent", "agent_id": "a", "task_id": "t", "inputs": inputs}
