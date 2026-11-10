"""run_sub_agent: sub-sessions, image paths, nesting limit, agent/task ids."""

import asyncio
import threading
import time

import pytest

from tool_helpers import run_tool, unframed, workbench  # noqa: F401
from visual_agent_forge.backend.core import agent_loader, task_loader
from visual_agent_forge.backend.core.job_broadcaster import broadcaster
from visual_agent_forge.backend.forge.tools import get_all_tools_map, resolve_tools
from visual_agent_forge.backend.forge.tools.library import run_sub_agent as module
from visual_agent_forge.backend.forge.tools.library.run_sub_agent import run_sub_agent


@pytest.fixture
def sub(workbench, monkeypatch):
    project = workbench.project
    project.agents_dir.mkdir(parents=True, exist_ok=True)
    (project.agents_dir / "vaf_image_analyzer.md").write_text("---\nname: vaf_image_analyzer\nmodel: m\n---\nLook.\n")
    (project.agents_dir / "vaf_default.md").write_text("---\nname: vaf_default\nmodel: m\n---\nHelp.\n")
    # Delegation needs a skill naming the agent
    skill = project.skills_dir / "delegate_test"
    skill.mkdir(parents=True, exist_ok=True)
    (skill / "SKILL.md").write_text("---\nname: delegate_test\nagents: [vaf_image_analyzer, vaf_default]\n---\nWhen and how.\n")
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
        run_sub_agent, workbench.project, prompt="Describe", agent="vaf_image_analyzer",
        images=["photo.png", "data:image/png;base64," + "A" * 200],
    )
    assert result == '{"answer": "a cat"}'
    job = jobs[0]
    assert job.agent_id == "vaf_image_analyzer" and job.isolated
    assert job.session_id.startswith("s1/child/sub_")
    assert job.images[0] == str((workbench.root / "s1" / "child" / "photo.png").resolve())
    assert job.images[1] == "A" * 200  # data URI prefix removed for Ollama


def test_no_delegation_without_a_skill(sub):
    """run_sub_agent runs only agents a skill of the caller names; the error
    says which ones the caller's skills cover."""
    workbench, jobs = sub
    run_tool(run_sub_agent, workbench.project, prompt="Hi", agent="vaf_default")
    assert jobs[-1].agent_id == "vaf_default"

    invented = run_tool(run_sub_agent, workbench.project, prompt="Hi", agent="weather_agent")
    assert invented.is_error and "No skill of yours covers the agent 'weather_agent'" in invented
    assert "vaf_default (skill delegate_test), vaf_image_analyzer (skill delegate_test)" in invented

    from visual_agent_forge.backend.forge.tools import ToolExecutor

    # The agent's own skills decide (the factory passes them as _allowed_skills)
    executor = ToolExecutor([run_sub_agent], context={
        "_project": workbench.project, "_session_id": "s1/child", "_allowed_skills": ["other_skill"]})
    refused = executor.execute("run_sub_agent", {"prompt": "Hi", "agent": "vaf_image_analyzer"})
    assert refused.is_error and "None of your skills hands work to a sub-agent" in refused
    assert len(jobs) == 1


@pytest.mark.parametrize("image", ["../../s2/foreign.png", "{outside}/secret.txt", "/etc/passwd", "c.txt"])
def test_images_follow_the_path_rules(sub, image):
    workbench, jobs = sub
    result = run_tool(run_sub_agent, workbench.project, prompt="x", agent="vaf_image_analyzer", images=[image.format(outside=workbench.outside)])
    assert result.is_error and not jobs


def test_nesting_is_limited(sub):
    workbench, jobs = sub
    (workbench.root / "s1" / "sub_a" / "sub_b").mkdir(parents=True)
    result = run_tool(run_sub_agent, workbench.project, session_id="s1/sub_a/sub_b", prompt="x", agent="vaf_default")
    assert result.is_error and "nested" in result and not jobs
    assert not run_tool(run_sub_agent, workbench.project, session_id="s1/sub_a", prompt="x", agent="vaf_default").is_error


def test_agent_and_task_ids_cannot_leave_their_folders(sub):
    workbench, _ = sub
    (workbench.project.path / "evil.md").write_text("---\nname: evil\nmodel: m\n---\nx\n")
    (workbench.project.path / "tasks").mkdir(exist_ok=True)
    for agent in ("../evil", "../../outside/secret"):
        with pytest.raises(FileNotFoundError):
            agent_loader.agent_file(workbench.project, agent)
    with pytest.raises(FileNotFoundError):
        task_loader.task_file(workbench.project.tasks_dir, "../evil")
    assert agent_loader.agent_file(workbench.project, "vaf_image_analyzer.md")[0] == "vaf_image_analyzer"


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
                      prompt=prompt, agent="vaf_image_analyzer")
    assert not result.is_error, result
    assert jobs[0].images == [str(image)]


def test_prompt_images_are_not_attached_twice_and_follow_the_path_rules(sub):
    workbench, jobs = sub
    image = _upload(workbench)
    run_tool(run_sub_agent, workbench.project, session_id="default_session", agent="vaf_image_analyzer",
             prompt="Compare test-ocr-image.png with ../s2/foreign.png and missing.jpg",
             images=["test-ocr-image.png"])
    assert jobs[0].images == [str(image)]  # foreign.png (other session) and missing.jpg ignored


def test_unknown_image_lists_the_available_ones(sub):
    workbench, jobs = sub
    _upload(workbench)
    (workbench.root / "default_session" / "scans").mkdir()
    (workbench.root / "default_session" / "scans" / "page1.jpg").write_bytes(b"jpg")
    result = run_tool(run_sub_agent, workbench.project, session_id="default_session",
                      prompt="x", agent="vaf_image_analyzer", images=["tset-ocr-image.png"])
    assert result.is_error and not jobs
    assert "scans/page1.jpg" in result and "test-ocr-image.png" in result


def test_the_answer_reports_the_knowledge_the_sub_agent_read(sub, monkeypatch):
    """The sub-agent's reading comes back with its answer: the caller can
    cite it, and the chat shows it as sources under the caller's answer."""
    from visual_agent_forge.backend.core.database import get_session_by_path
    from visual_agent_forge.backend.services.db_services import save_partial_steps, save_user_prompt_turn, start_assistant_message
    from visual_agent_forge.schemas.knowledge_sources import Source, find_sources

    workbench, _ = sub
    read = ("=== CONTEXT (document: contracts/miller.pdf) ===\n\n"
            "--- Chunk ID: 41 | Section: Contract > Terms ---\nText.\n\n"
            "--- Chunk ID: 42 [ANCHOR] | Section: Contract > Payment ---\nPayment within 30 days.")

    async def reading_worker(job_ctx):
        db = get_session_by_path(workbench.project.db_path)
        try:
            turn = save_user_prompt_turn(db=db, session_id=job_ctx.session_id, turn_index=0, prompt=job_ctx.prompt)
            message = start_assistant_message(db, turn, telemetry={})
            save_partial_steps(db, message, [{"type": "tool", "name": "knowledge_fetch_context_window",
                                              "args": {"chunk_id": 42}, "result": read, "is_error": False}])
        finally:
            db.close()
        return "Payment is due within 30 days."

    monkeypatch.setattr(module, "run_agent_worker", reading_worker)
    result = run_tool(run_sub_agent, workbench.project, prompt="Payment terms of Miller?", agent="vaf_default")
    assert str(result) == ("Payment is due within 30 days.\n\nKnowledge the sub-agent used:\n"
                           "- knowledge/contracts/miller.pdf (chunk 42; Contract > Payment)")
    caller_step = {"type": "tool", "name": "run_sub_agent", "result": str(result), "is_error": False}
    assert find_sources([caller_step]) == [Source("contracts/miller.pdf", 42, ["Contract > Payment"])]


# --- the sub-agent's job on the server loop ------------------------------------------------------

def run_in_job_thread(workbench, loop, cancel_event, **args):
    """The tool call as a job's worker thread makes it: with the job's
    server loop and stop signal in the context."""
    from visual_agent_forge.backend.forge.tools import ToolExecutor

    executor = ToolExecutor([run_sub_agent], context={
        "_project": workbench.project, "_session_id": "s1/child", "_approve": None,
        "_event_loop": loop, "_cancel_event": cancel_event,
    })
    return unframed(executor.execute("run_sub_agent", args))


def test_sub_agent_streams_on_the_server_loop(sub, monkeypatch):
    """The sub-agent's job publishes its steps to the loop it runs on. On a
    loop of its own the UI's queue (created on the server loop) was not woken:
    its steps arrived only when something else woke the server loop."""
    workbench, _ = sub

    async def worker(job_ctx):
        loop = asyncio.get_running_loop()  # as in run_agent_worker

        def job_thread():
            asyncio.run_coroutine_threadsafe(broadcaster.publish("sub-job", "step"), loop).result()
            time.sleep(1.5)  # the sub-agent keeps working

        await asyncio.to_thread(job_thread)
        return "done"

    monkeypatch.setattr(module, "run_agent_worker", worker)

    async def server():
        loop = asyncio.get_running_loop()
        queue = broadcaster.subscribe("sub-job")
        try:
            start = time.monotonic()
            call = asyncio.create_task(asyncio.to_thread(
                run_in_job_thread, workbench, loop, threading.Event(), prompt="x", agent="vaf_default"))
            event = await asyncio.wait_for(queue.get(), 5)
            waited = time.monotonic() - start
            return event, waited, await call
        finally:
            broadcaster.unsubscribe("sub-job", queue)

    event, waited, result = asyncio.run(server())
    assert event == "step" and waited < 1.0
    assert result == "done"


def test_stopping_the_job_stops_its_sub_agent(sub, monkeypatch):
    """The calling job's thread waits for the sub-agent; stopping the job
    cancels the sub-agent's job instead of waiting for its end."""
    workbench, _ = sub
    cancelled = []

    async def worker(job_ctx):
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            cancelled.append(job_ctx.agent_id)
            raise
        return "finished"

    monkeypatch.setattr(module, "run_agent_worker", worker)

    async def server():
        stop = threading.Event()
        call = asyncio.create_task(asyncio.to_thread(
            run_in_job_thread, workbench, asyncio.get_running_loop(), stop, prompt="x", agent="vaf_default"))
        await asyncio.sleep(0.3)
        stop.set()  # what run_agent_worker does when the job is cancelled
        result = await asyncio.wait_for(call, 5)
        await asyncio.sleep(0.05)  # the cancellation reaches the sub-agent's task
        return result

    start = time.monotonic()
    result = asyncio.run(server())
    assert time.monotonic() - start < 5
    assert result.is_error and "Stopped together with the job" in result
    assert cancelled == ["vaf_default"]


def test_without_a_server_loop_async_tools_still_run(sub):
    """Tests and scripts call tools without a loop: a temporary one is used."""
    workbench, jobs = sub
    assert run_in_job_thread(workbench, None, None, prompt="x", agent="vaf_default") == '{"answer": "a cat"}'


def test_outside_content_of_the_caller_counts_in_the_sub_agent(sub):
    """The caller wrote the prompt with what it had read: a lasting write
    of the sub-agent asks too."""
    from visual_agent_forge.backend.forge.tools import ToolExecutor
    from visual_agent_forge.backend.forge.tools.tool_executor import EXTERNAL_SEEN_KEY

    workbench, jobs = sub
    context = {"_project": workbench.project, "_session_id": "s1/child",
               "_allowed_skills": ["delegate_test"]}
    for seen, expected in ((set(), None), ({"scrape_website"}, {"the calling agent's context"})):
        ToolExecutor([run_sub_agent], context={**context, EXTERNAL_SEEN_KEY: seen}).execute(
            "run_sub_agent", {"prompt": "x", "agent": "vaf_default"})
        assert jobs[-1].external_seen == expected
