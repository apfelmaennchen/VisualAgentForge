"""run_sub_agent: sub-sessions, image paths, nesting limit, agent/task ids."""

import pytest

from tool_helpers import run_tool, workbench  # noqa: F401
from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import JobExecutionFactory
from visual_agent_forge.backend.forge.tools import get_all_tools_map, resolve_tools
from visual_agent_forge.backend.forge.tools.library import run_sub_agent as module
from visual_agent_forge.backend.forge.tools.library.run_sub_agent import run_sub_agent


@pytest.fixture
def sub(workbench, monkeypatch):
    project = workbench.project
    project.agents_dir.mkdir(parents=True, exist_ok=True)
    (project.agents_dir / "image_analyzer.md").write_text("---\nname: image_analyzer\nmodel: m\n---\nLook.\n")
    (project.agents_dir / "default_agent.md").write_text("---\nname: default_agent\nmodel: m\n---\nHelp.\n")
    (workbench.root / "s1" / "child" / "photo.png").write_bytes(b"\x89PNG fake")
    (workbench.root / "s2" / "foreign.png").write_bytes(b"\x89PNG fake")
    jobs = []

    async def fake_worker(job_ctx):
        jobs.append(job_ctx)
        return {"answer": "a cat"}

    monkeypatch.setattr(module, "run_agent_worker", fake_worker)
    return workbench, jobs


def test_runs_in_a_sub_session_with_resolved_images(sub):
    workbench, jobs = sub
    result = run_tool(
        run_sub_agent, workbench.project, prompt="Describe", agent="image_analyzer",
        images=["photo.png", "data:image/png;base64," + "A" * 200],
    )
    assert result == '{"answer": "a cat"}'
    job = jobs[0]
    assert job.agent_id == "image_analyzer" and job.isolated
    assert job.session_id.startswith("s1/child/sub_")
    assert job.images[0] == str((workbench.root / "s1" / "child" / "photo.png").resolve())
    assert job.images[1] == "A" * 200  # data URI prefix removed for Ollama


def test_default_agent_is_an_agent_not_a_model(sub):
    workbench, jobs = sub
    run_tool(run_sub_agent, workbench.project, prompt="Hi")
    assert jobs[0].agent_id == "default_agent"


@pytest.mark.parametrize("image", ["../../s2/foreign.png", "{outside}/secret.txt", "/etc/passwd", "c.txt"])
def test_images_follow_the_path_rules(sub, image):
    workbench, jobs = sub
    result = run_tool(run_sub_agent, workbench.project, prompt="x", images=[image.format(outside=workbench.outside)])
    assert result.is_error and not jobs


def test_nesting_is_limited(sub):
    workbench, jobs = sub
    (workbench.root / "s1" / "sub_a" / "sub_b").mkdir(parents=True)
    result = run_tool(run_sub_agent, workbench.project, session_id="s1/sub_a/sub_b", prompt="x")
    assert result.is_error and "nested" in result and not jobs
    assert not run_tool(run_sub_agent, workbench.project, session_id="s1/sub_a", prompt="x").is_error


def test_agent_and_task_ids_cannot_leave_their_folders(sub):
    workbench, _ = sub
    (workbench.project.path / "evil.md").write_text("---\nname: evil\nmodel: m\n---\nx\n")
    (workbench.project.path / "tasks").mkdir(exist_ok=True)
    for agent in ("../evil", "../../outside/secret"):
        with pytest.raises(FileNotFoundError):
            JobExecutionFactory.resolve_agent_file(workbench.project, agent)
    with pytest.raises(FileNotFoundError):
        JobExecutionFactory.resolve_task_file(workbench.project.path, "../evil")
    assert JobExecutionFactory.resolve_agent_file(workbench.project, "image_analyzer.md")[0] == "image_analyzer"


def test_tool_name_and_legacy_spelling():
    assert "run_sub_agent" in get_all_tools_map()
    assert resolve_tools(["run_sub_agent.py", "run_sub_agent"]) == [get_all_tools_map()["run_sub_agent"]]
