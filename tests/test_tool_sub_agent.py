"""run_sub_agent: sub-sessions, image paths, nesting limit, agent/task ids."""

import pytest

from tool_helpers import run_tool, workbench  # noqa: F401
from visual_agent_forge.backend.core import agent_loader, task_loader
from visual_agent_forge.backend.forge.tools import get_all_tools_map, resolve_tools
from visual_agent_forge.backend.forge.tools.library import run_sub_agent as module
from visual_agent_forge.backend.forge.tools.library.run_sub_agent import run_sub_agent


@pytest.fixture
def sub(workbench, monkeypatch):
    project = workbench.project
    project.agents_dir.mkdir(parents=True, exist_ok=True)
    (project.agents_dir / "image_analyzer.md").write_text("---\nname: image_analyzer\nmodel: m\n---\nLook.\n")
    (project.agents_dir / "default_agent.md").write_text("---\nname: default_agent\nmodel: m\n---\nHelp.\n")
    # Delegation needs a skill naming the agent
    skill = project.skills_dir / "delegate_test"
    skill.mkdir(parents=True, exist_ok=True)
    (skill / "SKILL.md").write_text("---\nname: delegate_test\nagents: [image_analyzer, default_agent]\n---\nWhen and how.\n")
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


def test_no_delegation_without_a_skill(sub):
    """run_sub_agent runs only agents a skill of the caller names; the error
    says which ones the caller's skills cover."""
    workbench, jobs = sub
    run_tool(run_sub_agent, workbench.project, prompt="Hi", agent="default_agent")
    assert jobs[-1].agent_id == "default_agent"

    invented = run_tool(run_sub_agent, workbench.project, prompt="Hi", agent="weather_agent")
    assert invented.is_error and "No skill of yours covers the agent 'weather_agent'" in invented
    assert "default_agent (skill delegate_test), image_analyzer (skill delegate_test)" in invented

    from visual_agent_forge.backend.forge.tools import ToolExecutor

    # The agent's own skills decide (the factory passes them as _allowed_skills)
    executor = ToolExecutor([run_sub_agent], context={
        "_project": workbench.project, "_session_id": "s1/child", "_allowed_skills": ["other_skill"]})
    refused = executor.execute("run_sub_agent", {"prompt": "Hi", "agent": "image_analyzer"})
    assert refused.is_error and "None of your skills hands work to a sub-agent" in refused
    assert len(jobs) == 1


@pytest.mark.parametrize("image", ["../../s2/foreign.png", "{outside}/secret.txt", "/etc/passwd", "c.txt"])
def test_images_follow_the_path_rules(sub, image):
    workbench, jobs = sub
    result = run_tool(run_sub_agent, workbench.project, prompt="x", agent="image_analyzer", images=[image.format(outside=workbench.outside)])
    assert result.is_error and not jobs


def test_nesting_is_limited(sub):
    workbench, jobs = sub
    (workbench.root / "s1" / "sub_a" / "sub_b").mkdir(parents=True)
    result = run_tool(run_sub_agent, workbench.project, session_id="s1/sub_a/sub_b", prompt="x", agent="default_agent")
    assert result.is_error and "nested" in result and not jobs
    assert not run_tool(run_sub_agent, workbench.project, session_id="s1/sub_a", prompt="x", agent="default_agent").is_error


def test_agent_and_task_ids_cannot_leave_their_folders(sub):
    workbench, _ = sub
    (workbench.project.path / "evil.md").write_text("---\nname: evil\nmodel: m\n---\nx\n")
    (workbench.project.path / "tasks").mkdir(exist_ok=True)
    for agent in ("../evil", "../../outside/secret"):
        with pytest.raises(FileNotFoundError):
            agent_loader.agent_file(workbench.project, agent)
    with pytest.raises(FileNotFoundError):
        task_loader.task_file(workbench.project.tasks_dir, "../evil")
    assert agent_loader.agent_file(workbench.project, "image_analyzer.md")[0] == "image_analyzer"


def test_tool_name_and_legacy_spelling():
    assert "run_sub_agent" in get_all_tools_map()
    assert resolve_tools(["run_sub_agent.py", "run_sub_agent"]) == [get_all_tools_map()["run_sub_agent"]]


# --- images named only in the prompt (what most models do) ---------------------------


def _upload(workbench):
    """A chat upload: workbench/default_session/test-ocr-image.png"""
    folder = workbench.root / "default_session"
    folder.mkdir(parents=True, exist_ok=True)
    image = folder / "test-ocr-image.png"
    image.write_bytes(b"\x89PNG fake")
    return image.resolve()


@pytest.mark.parametrize(
    "prompt",
    [
        "Please extract all text from test-ocr-image.png and rate its readability.",
        "Analyse the image 'default_session/test-ocr-image.png'.",
        "Describe TEST-OCR-IMAGE.PNG",  # case of the extension
    ],
)
def test_image_named_in_the_prompt_is_attached(sub, prompt):
    workbench, jobs = sub
    image = _upload(workbench)
    if prompt.startswith("Describe"):
        image.rename(image.with_name("TEST-OCR-IMAGE.PNG"))
        image = image.with_name("TEST-OCR-IMAGE.PNG")
    result = run_tool(run_sub_agent, workbench.project, session_id="default_session",
                      prompt=prompt, agent="image_analyzer")
    assert not result.is_error, result
    assert jobs[0].images == [str(image)]


def test_prompt_images_are_not_attached_twice_and_follow_the_path_rules(sub):
    workbench, jobs = sub
    image = _upload(workbench)
    run_tool(run_sub_agent, workbench.project, session_id="default_session", agent="image_analyzer",
             prompt="Compare test-ocr-image.png with ../s2/foreign.png and missing.jpg",
             images=["test-ocr-image.png"])
    assert jobs[0].images == [str(image)]  # foreign.png (other session) and missing.jpg ignored


def test_unknown_image_lists_the_available_ones(sub):
    workbench, jobs = sub
    _upload(workbench)
    (workbench.root / "default_session" / "scans").mkdir()
    (workbench.root / "default_session" / "scans" / "page1.jpg").write_bytes(b"jpg")
    result = run_tool(run_sub_agent, workbench.project, session_id="default_session",
                      prompt="x", agent="image_analyzer", images=["tset-ocr-image.png"])
    assert result.is_error and not jobs
    assert "scans/page1.jpg" in result and "test-ocr-image.png" in result
