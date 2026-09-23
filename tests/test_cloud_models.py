"""Ollama cloud models: recognised, allowed per project, visible."""

import asyncio

import pytest

from flow_helpers import make_project
from visual_agent_forge.backend.forge.ollama_agent.agent_factory import (
    AgentFactory,
    CloudModelNotAllowedError,
)
from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import JobExecutionFactory
from visual_agent_forge.backend.services import job_service
from visual_agent_forge.backend.services.flows.flow_check_service import check_flow
from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderService
from visual_agent_forge.schemas.models import cloud_allowed, is_cloud_model


@pytest.mark.parametrize(
    "model, cloud",
    [
        ("gpt-oss:120b-cloud", True),
        ("kimi-k2:1t-cloud", True),
        ("qwen3-coder:480b-cloud", True),
        ("deepseek-v3.1:671b-cloud", True),
        ("some-model:cloud", True),
        ("qwen3.5:9b", False),
        ("cloudy-model:7b", False),
        ("gemma4:31b", False),
        ("", False),
        (None, False),
    ],
)
def test_is_cloud_model(model, cloud):
    assert is_cloud_model(model) is cloud


@pytest.mark.parametrize("value, allowed", [("true", True), ("Yes", True), ("1", True), ("false", False), ("", False), (None, False)])
def test_cloud_allowed(value, allowed):
    assert cloud_allowed(value) is allowed


@pytest.fixture
def project(tmp_path):
    project = make_project(tmp_path)
    for folder in ("agents", "tasks", "flows"):
        (tmp_path / folder).mkdir()
    (tmp_path / "agents" / "heavy.md").write_text("---\nname: heavy\nmodel: gpt-oss:120b-cloud\n---\nThink hard.\n")
    (tmp_path / "agents" / "local.md").write_text("---\nname: local\nmodel: qwen3.5:9b\n---\nHelp.\n")
    (tmp_path / "tasks" / "t.md").write_text("---\nname: t\n---\nDo it.\n")
    return project


def test_factory_refuses_cloud_models_unless_allowed(project):
    factory = AgentFactory(project_dir=project.path)
    with pytest.raises(CloudModelNotAllowedError, match="ALLOW_CLOUD_MODELS=true"):
        factory.create_from_file(project.agents_dir / "heavy.md", allow_cloud=False)
    assert factory.create_from_file(project.agents_dir / "heavy.md", allow_cloud=True).model == "gpt-oss:120b-cloud"
    assert factory.create_from_file(project.agents_dir / "local.md", allow_cloud=False).model == "qwen3.5:9b"


def test_job_with_cloud_agent_fails_before_any_model_call(project):
    job = JobExecutionFactory.resolve_job(project=project, session_id="s", agent_id="heavy", prompt="Hi", isolated=True)
    with pytest.raises(CloudModelNotAllowedError):
        asyncio.run(job_service.run_agent_worker(job))


FLOW = """---
name: F
steps:
  - id: think
    type: agent
    agent_id: heavy
    task_id: t
---
"""


def test_flow_check_reports_disallowed_cloud_agents(project):
    flow = FlowLoaderService().load_flow_from_text(FLOW, "f")
    problems = [p.message for p in check_flow(flow, project) if p.severity == "error"]
    assert any("cloud model 'gpt-oss:120b-cloud'" in p for p in problems)

    (project.path / ".env").write_text("ALLOW_CLOUD_MODELS=true\n")
    assert not [p for p in check_flow(flow, project) if p.severity == "error"]


def test_agent_step_records_the_model(project, monkeypatch):
    from visual_agent_forge.backend.services.flows.step_handlers import agent_handler
    from visual_agent_forge.backend.services.flows.step_handlers.base import FlowExecutionContext
    from visual_agent_forge.schemas.flow_runs import FlowRunState, StepRunState

    async def fake_worker(job_ctx):
        return "ok"

    monkeypatch.setattr(agent_handler, "run_agent_worker", fake_worker)
    flow = FlowLoaderService().load_flow_from_text(FLOW, "f")
    run = FlowRunState(execution_id="r", flow_id="f", session_id="s")
    run.steps["think"] = StepRunState(path="think", step_id="think", step_type="agent", job_id="job-1")
    context = FlowExecutionContext(run=run, flow_config=flow, project=project, project_dir=project.path)
    asyncio.run(agent_handler.AgentStepHandler().execute(flow.steps[0], 0, context, {}))
    assert run.steps["think"].model == "gpt-oss:120b-cloud"
