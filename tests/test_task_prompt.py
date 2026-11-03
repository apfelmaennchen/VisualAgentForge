"""A task as chat prompt: the tasks API (list, prompt with inputs, rendered
like a flow step) and the dialog's form helpers (no browser)."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from flow_helpers import make_project
from visual_agent_forge.backend.api.v1.endpoints import tasks as tasks_endpoint
from visual_agent_forge.backend.core.project_loader import get_current_project
from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import resolve_job
from visual_agent_forge.frontend.components.chat_ui.task_prompt import input_fields, missing_inputs
from visual_agent_forge.schemas.tasks import TaskSummary


def client_for(tmp_path):
    project = make_project(tmp_path)
    (tmp_path / "tasks" / "mail").mkdir(parents=True)
    (tmp_path / "tasks" / "brief.md").write_text(
        "---\nname: Research brief\ndescription: A one-page brief.\ninput_variables: [topic, notes]\n---\n"
        "Write a brief about {{ topic }}.\nNotes: {{ notes }}\n", encoding="utf-8")
    (tmp_path / "tasks" / "mail" / "old.md").write_text("---\nname: Old\n---\nx\n", encoding="utf-8")
    (tmp_path / "tasks" / "triage.md").write_text(
        "---\nname: Triage\ninput_variables: [mailbox]\noutput_format: json\n"
        "output_schema: {type: object, properties: {urgent: {type: array}}}\n---\nSort {{ mailbox }}.\n",
        encoding="utf-8")
    app = FastAPI()
    app.include_router(tasks_endpoint.router, prefix="/tasks")
    app.dependency_overrides[get_current_project] = lambda: project
    return TestClient(app), project


def test_list(tmp_path):
    client, _ = client_for(tmp_path)
    tasks = {t["task_id"]: t for t in client.get("/tasks").json()["tasks"]}
    assert tasks["brief"]["input_variables"] == ["topic", "notes"] and tasks["brief"]["name"] == "Research brief"
    assert tasks["triage"]["output_format"] == "json"
    assert "mail/old" not in tasks  # sub-folders cannot be run


def test_prompt_is_the_flow_steps_prompt(tmp_path):
    client, project = client_for(tmp_path)
    inputs = {"topic": "heat pumps", "notes": "focus on costs"}
    prompt = client.post("/tasks/brief/prompt", json={"inputs": inputs}).json()["prompt"]
    project.agents_dir.mkdir(parents=True)
    (project.agents_dir / "a.md").write_text("---\nname: a\nmodel: m\n---\nWork.\n", encoding="utf-8")
    job = resolve_job(project=project, session_id="s", agent_id="a", task_id="brief",
                                          task_inputs=inputs)
    assert prompt == "Write a brief about heat pumps.\nNotes: focus on costs" == job.prompt


def test_json_task_asks_for_its_schema(tmp_path):
    client, _ = client_for(tmp_path)
    prompt = client.post("/tasks/triage/prompt", json={"inputs": {"mailbox": "INBOX"}}).json()["prompt"]
    assert prompt.startswith("Sort INBOX.") and "Answer as JSON matching this schema" in prompt and '"urgent"' in prompt


def test_json_task_sends_ollama_its_format(tmp_path):
    """Ollama takes a JSON schema or "json" as `format`: the schema when the
    task has one, else "json" (not OpenAI's {"type": "json_object"})."""
    _, project = client_for(tmp_path)
    (tmp_path / "tasks" / "loose.md").write_text(
        "---\nname: Loose\noutput_format: json\n---\nAnswer as JSON.\n", encoding="utf-8")
    project.agents_dir.mkdir(parents=True)
    (project.agents_dir / "a.md").write_text("---\nname: a\nmodel: m\n---\nWork.\n", encoding="utf-8")
    job = resolve_job(project=project, session_id="s", agent_id="a", task_id="loose")
    assert job.response_format == "json"
    job = resolve_job(project=project, session_id="s", agent_id="a", task_id="triage", task_inputs={"mailbox": "x"})
    assert job.response_format == {"type": "object", "properties": {"urgent": {"type": "array"}}}
    job = resolve_job(project=project, session_id="s", agent_id="a", task_id="brief",
                      task_inputs={"topic": "t", "notes": "n"})
    assert job.response_format is None


def test_missing_inputs_and_unknown_task(tmp_path):
    client, _ = client_for(tmp_path)
    res = client.post("/tasks/brief/prompt", json={"inputs": {"topic": "x", "notes": "  "}})
    assert res.status_code == 422 and "notes" in res.json()["detail"]
    assert client.post("/tasks/nope/prompt", json={"inputs": {}}).status_code == 404


def test_form_fields():
    task = TaskSummary(task_id="t", name="t", input_variables=["topic", "email_body", "notes"])
    assert [(f["name"], f["type"]) for f in input_fields(task)] == [
        ("topic", "text"), ("email_body", "textarea"), ("notes", "textarea")]
    assert missing_inputs(task, {"topic": "x", "email_body": " "}) == ["email_body", "notes"]


def test_tasks_view_helpers():
    from visual_agent_forge.frontend.components.tasks_ui import run_label, session_for

    task = TaskSummary(task_id="brief", name="Research brief", input_variables=["topic"])
    assert session_for("brief") == "task-brief" and session_for(None) == "task-none"
    assert run_label(task, {"topic": "heat pumps"}) == "▶ Task **Research brief**\n- topic: heat pumps"


def test_jobs_client_sends_a_task(tmp_path):
    import asyncio

    import httpx

    from visual_agent_forge.frontend.api_clients.backend_api_client.jobs_client import JobsClient

    sent = {}

    def handler(request):
        import json as _json
        sent.update(_json.loads(request.content))
        return httpx.Response(200, json={"job_id": "job-1", "project_slug": "demo", "status": "started"})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await JobsClient(client, "http://t").start(
                agent_id="a", session_id="task-brief", task_id="brief", task_inputs={"topic": "x"})

    job_id, err = asyncio.run(go())
    assert err is None and job_id == "job-1"
    assert sent["task_id"] == "brief" and sent["task_inputs"] == {"topic": "x"} and "prompt" not in sent
