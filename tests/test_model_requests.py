"""What the model got: a job's last model call, kept in memory for the
telemetry's dialog, word for word, never stored."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from flow_helpers import make_project
from visual_agent_forge.backend.api.v1.endpoints import jobs as jobs_endpoint
from visual_agent_forge.backend.core.project_loader import get_current_project
from visual_agent_forge.backend.services import model_requests
from visual_agent_forge.frontend.components.model_request_dialog import groups, message_heading, summary_line


class FakeClient:
    def __init__(self):
        self.calls = []

    def chat(self, **kwargs):
        self.calls.append(kwargs)
        return {"message": {"content": "ok"}}

    def show(self, name):
        return {"name": name}


def test_the_last_call_is_kept_as_it_was_sent():
    client = FakeClient()
    recording = model_requests.RecordingClient(client, "job-1")
    messages = [{"role": "system", "content": "You are Trico."},
                {"role": "user", "content": "Read it", "images": ["aGk="]}]
    recording.chat(model="gemma4:12b", messages=messages, options={"num_ctx": 32768}, think=False,
                   tools=[{"type": "function", "function": {"name": "read_pdf"}}], stream=True)
    # The orchestrator goes on appending to the same list: the copy stays as it was
    messages.append({"role": "assistant", "content": "", "tool_calls": [
        {"function": {"name": "read_pdf", "arguments": {"path": "a.pdf"}}}]})
    first = model_requests.last("job-1")
    assert [m.role for m in first.messages] == ["system", "user"] and first.messages[1].images == 1
    assert first.tools == ["read_pdf"] and first.options == {"num_ctx": 32768} and first.calls == 1

    messages.append({"role": "tool", "content": "page text", "tool_name": "read_pdf"})
    recording.chat(model="gemma4:12b", messages=messages, options={}, format={"type": "object"})
    second = model_requests.last("job-1")
    assert second.calls == 2 and second.json_format and len(second.messages) == 4
    assert second.messages[2].tool_calls == [{"name": "read_pdf", "arguments": {"path": "a.pdf"}}]
    assert message_heading(4, second.messages[3]) == "4 · tool (read_pdf) · 9 characters"
    # The call itself goes through unchanged; other client methods too
    assert len(client.calls) == 2 and recording.show("x") == {"name": "x"}


def test_only_the_newest_jobs_are_kept(monkeypatch):
    monkeypatch.setattr(model_requests, "KEPT_JOBS", 2)
    for job in ("a", "b", "c"):
        model_requests.record(job, {"model": "m", "messages": []})
    assert model_requests.last("a") is None and model_requests.last("c") is not None


def test_the_endpoint_says_why_a_call_is_not_there(tmp_path):
    app = FastAPI()
    app.include_router(jobs_endpoint.router, prefix="/jobs")
    app.dependency_overrides[get_current_project] = lambda: make_project(tmp_path)
    api = TestClient(app)
    model_requests.record("job-9", {"model": "gemma4:12b", "messages": [{"role": "user", "content": "hi"}]})
    answer = api.get("/jobs/job-9/model_request")
    assert answer.status_code == 200 and answer.json()["messages"][0]["content"] == "hi"
    missing = api.get("/jobs/gone/model_request")
    assert missing.status_code == 404 and "in memory only" in missing.json()["detail"]


def test_the_messages_are_marked_with_their_turn():
    # Two earlier turns (14 with a tool call, 15), then this answer with a note of the orchestrator
    messages = [
        {"role": "system", "content": "You are Trico."},
        {"role": "user", "content": "Read a.pdf"},
        {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "read_pdf", "arguments": {}}}]},
        {"role": "tool", "content": "[shortened from 9,000 characters] …", "tool_name": "read_pdf"},
        {"role": "assistant", "content": "It is about bees."},
        {"role": "user", "content": "And b.pdf?"},
        {"role": "assistant", "content": "About wasps."},
        {"role": "user", "content": "Compare them"},
        {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "read_pdf", "arguments": {}}}]},
        {"role": "tool", "content": "text", "tool_name": "read_pdf"},
        {"role": "user", "content": "[SYSTEM ANNOUNCEMENT: one round left]"},
    ]
    model_requests.record("job-t", {"model": "m", "messages": messages}, [14, 15])
    request = model_requests.last("job-t")
    assert [m.turn for m in request.messages] == [None, 14, 14, 14, 14, 15, 15, None, None, None, None]
    assert request.earlier_turns == [14, 15]
    parts = groups(request)
    assert [heading for heading, _ in parts] == [
        "System prompt",
        "Earlier turn 14 · 4 messages · tool results shortened to outlines",
        "Earlier turn 15 · 2 messages · whole",
        "This answer · 4 messages",
    ]
    assert [index for index, _ in parts[3][1]] == [8, 9, 10, 11]
    assert summary_line(request) == ("Sent: the system prompt, 2 earlier turns (14–15), this answer. "
                                     "Turns 1–13 were not sent (the session history has them).")
