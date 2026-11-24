"""Project events: what an open page is told instead of asking (a review
begins or ends, a job starts in a session)."""

import asyncio
import threading

from flow_helpers import make_project
from visual_agent_forge.backend.core import project_events
from visual_agent_forge.backend.core.job_broadcaster import broadcaster
from visual_agent_forge.backend.services.flows.flow_run_manager import FlowRunManager
from visual_agent_forge.schemas.dashboard import ProjectEvent
from visual_agent_forge.schemas.flow_runs import FlowInputRequest, FlowRunRequest, FlowRunStatus

REVIEW_FLOW = '''---
name: Needs a person
steps:
  - id: ask
    type: hitl
    message: "Please confirm."
    form:
      - name: ok
        type: bool
---
'''


def drain(queue):
    return [queue.get_nowait() for _ in range(queue.qsize())]


def test_a_review_beginning_and_ending_changes_what_waits(tmp_path):
    project = make_project(tmp_path)
    project.flows_dir.mkdir(parents=True)
    (project.flows_dir / "review.md").write_text(REVIEW_FLOW)
    manager = FlowRunManager()
    channel = project_events.channel(project.id)

    async def main():
        queue = broadcaster.subscribe(channel)
        run = await manager.start(project, "review", FlowRunRequest(inputs={}))
        await manager.wait(run.execution_id)
        waits = await manager.get(project, run.execution_id)
        at_review = drain(queue)
        await manager.submit_input(project, run.execution_id, FlowInputRequest(path="ask", values={"ok": True}))
        await manager.wait(run.execution_id)
        done = await manager.get(project, run.execution_id)
        after = drain(queue)
        await manager.delete(project, run.execution_id)
        deleted = drain(queue)
        broadcaster.unsubscribe(channel, queue)
        return waits, at_review, done, after, deleted

    waits, at_review, done, after, deleted = asyncio.run(main())
    assert waits.status is FlowRunStatus.AWAITING_INPUT and done.status is FlowRunStatus.COMPLETED
    for events in (at_review, after, deleted):
        assert events and all(e.kind == "waiting_changed" for e in events)


def test_a_worker_thread_publishes_through_the_loop(tmp_path):
    channel = project_events.channel("p1")

    async def main():
        queue = broadcaster.subscribe(channel)
        loop = asyncio.get_running_loop()
        event = ProjectEvent(kind="job_started", session_id="chat", job_id="j1", agent_id="a")
        thread = threading.Thread(target=project_events.publish_from_thread, args=(loop, "p1", event))
        thread.start()
        thread.join()
        received = await asyncio.wait_for(queue.get(), 1)
        broadcaster.unsubscribe(channel, queue)
        return received

    received = asyncio.run(main())
    assert received.kind == "job_started" and received.session_id == "chat"


def test_a_closed_loop_is_no_error():
    loop = asyncio.new_event_loop()
    loop.close()
    project_events.publish_from_thread(loop, "p1", ProjectEvent(kind="waiting_changed"))


def test_a_trigger_event_tells_the_dashboard_too():
    from visual_agent_forge.backend.services.flows import trigger_service

    channel = project_events.channel("p1")

    async def main():
        queue = broadcaster.subscribe(channel)
        trigger_service.publish("p1", "chat", "mail", "started", "run-1")
        broadcaster.unsubscribe(channel, queue)
        return drain(queue)

    assert [e.kind for e in asyncio.run(main())] == ["triggers_changed"]
