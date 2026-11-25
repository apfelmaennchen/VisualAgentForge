"""Webhook triggers: the secret URL, what a request may do, signatures,
duplicates, limits, and that nothing leaks (token, credentials)."""

import asyncio
import hashlib
import hmac
import json
import logging

import httpx
import pytest
from fastapi import FastAPI

from flow_helpers import make_project
from visual_agent_forge.backend.api.v1.endpoints import flows as flows_endpoint
from visual_agent_forge.backend.api.v1.endpoints import hooks as hooks_endpoint
from visual_agent_forge.backend.core.project_loader import get_current_project
from visual_agent_forge.backend.services.flows import trigger_store, trigger_webhook
from visual_agent_forge.backend.services.flows import trigger_service as service_module
from visual_agent_forge.backend.services.flows.flow_check_service import check_flow
from visual_agent_forge.backend.services.flows.trigger_service import TriggerService
from visual_agent_forge.config import settings
from visual_agent_forge.schemas.flow_runs import FlowRunState, FlowRunStatus
from visual_agent_forge.schemas.flows import FlowConfig

INPUTS = "inputs:\n  - name: order\n  - name: customer\n    required: false\n"


@pytest.fixture
def project(tmp_path):
    return make_project(tmp_path)


@pytest.fixture
def started(monkeypatch):
    calls = []

    async def start(project, flow_id, request):
        calls.append(request.inputs)
        return FlowRunState(execution_id=f"run-{len(calls)}", flow_id=flow_id, session_id="s",
                            status=FlowRunStatus.RUNNING)

    monkeypatch.setattr(service_module.flow_run_manager, "start", start)
    return calls


BOTH = "    inputs:\n      order: '{{ body.id }}'\n      customer: '{{ body.customer.name }}'\n"


def write_flow(project, webhook_yaml="    webhook: true\n", inputs_yaml="    inputs:\n      order: '{{ body.id }}'\n"):
    project.flows_dir.mkdir(parents=True, exist_ok=True)
    (project.flows_dir / "orders.md").write_text(
        f"---\nname: orders\n{INPUTS}triggers:\n  - id: hook\n{webhook_yaml}{inputs_yaml}steps:\n"
        "  - id: s\n    type: script\n    script: noop\n---\n```python\ndef noop():\n    return 1\n```\n"
    )


def app_for(service, project, monkeypatch):
    monkeypatch.setattr(hooks_endpoint, "trigger_service", service)
    monkeypatch.setattr(flows_endpoint, "trigger_service", service)
    app = FastAPI()
    app.include_router(hooks_endpoint.router, prefix="/api/v1/hooks")
    app.include_router(flows_endpoint.router, prefix="/api/v1/flows")
    app.dependency_overrides[get_current_project] = lambda: project
    return app


def scenario(project, monkeypatch, steps):
    """Runs `steps(client, service)` against the app; the trigger is switched on first."""
    async def main():
        service = TriggerService()
        app = app_for(service, project, monkeypatch)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            switched = await client.put("/api/v1/flows/orders/triggers/hook", json={"enabled": True})
            assert switched.status_code == 200, switched.text
            token = switched.json()["url"].rsplit("/", 1)[1]
            result = await steps(client, service, token)
        await service.stop()
        return result
    return asyncio.run(main())


# --- the field and the check ------------------------------------------------------------------------

def test_webhook_fields():
    config = FlowConfig(id="f", name="f", steps=[], triggers=[{"webhook": True}, {"id": "gh", "webhook": {
        "get": True, "signature_header": "X-Hub-Signature-256", "signature_secret": "GH_SECRET"}}])
    assert [(t.kind, t.spec) for t in config.triggers] == [("webhook", "POST"), ("webhook", "GET/POST")]
    with pytest.raises(ValueError, match="go together"):
        FlowConfig(id="f", name="f", steps=[], triggers=[{"webhook": {"signature_header": "X-Sig"}}])


def test_check_fills_the_inputs_from_the_example(project):
    def problems(example, env=None):
        project.env_vars = env or {}
        config = FlowConfig(id="f", name="f", steps=[], inputs=[{"name": "order", "type": "number"}],
                            triggers=[{"webhook": {"example": example, "signature_header": "X-Sig",
                                                   "signature_secret": "SHOP_SECRET"},
                                       "inputs": {"order": "{{ body.id }}"}}])
        return [(p.severity, p.message) for p in check_flow(config, project) if (p.field or "").startswith("triggers.")]

    assert problems({"id": 42}, {"SHOP_SECRET": "s"}) == []
    assert "with its example" in problems({"no_id": 1}, {"SHOP_SECRET": "s"})[0][1]
    assert problems({"id": 42}) == [("warning", "Trigger 'webhook': the signature secret SHOP_SECRET is not "
                                                "set in the project's .env.")]


# --- the request ---------------------------------------------------------------------------------------

def test_parse_body():
    assert trigger_webhook.parse_body(b'{"a": 1}', "application/json") == ({"a": 1}, '{"a": 1}')
    assert trigger_webhook.parse_body(b"a=1&b=x+y", "application/x-www-form-urlencoded")[0] == {"a": "1", "b": "x y"}
    assert trigger_webhook.parse_body(b"hello", "text/plain")[0] == "hello"
    assert trigger_webhook.parse_body(b'[1]', "")[0] == [1]  # JSON without a content type
    with pytest.raises(trigger_webhook.HookRefused) as refused:
        trigger_webhook.parse_body(b"{nope", "application/json")
    assert refused.value.status == 400


def test_a_call_starts_the_flow_with_the_body(project, started, monkeypatch):
    write_flow(project, inputs_yaml=BOTH)

    async def steps(client, service, token):
        called = await client.post(f"/api/v1/hooks/{token}", json={"id": 4711, "customer": {"name": "Anna"}},
                                   headers={"Authorization": "Bearer x"})
        return called

    called = scenario(project, monkeypatch, steps)
    assert called.status_code == 202 and called.json() == {"outcome": "started", "execution_id": "run-1"}
    assert started == [{"order": 4711, "customer": "Anna"}]
    fire = trigger_store.recent(project.db_path, "orders")["hook"][0]
    assert fire.outcome == "started" and '"id": 4711' in fire.subject


def test_unknown_switched_off_and_replaced_urls_are_not_found(project, started, monkeypatch):
    write_flow(project)

    async def steps(client, service, token):
        answers = {"unknown": (await client.post("/api/v1/hooks/nope", json={})).status_code}
        rotated = await client.post("/api/v1/flows/orders/triggers/hook/rotate")
        new_token = rotated.json()["url"].rsplit("/", 1)[1]
        answers["old after new URL"] = (await client.post(f"/api/v1/hooks/{token}", json={"id": 1})).status_code
        answers["new"] = (await client.post(f"/api/v1/hooks/{new_token}", json={"id": 1})).status_code
        await client.put("/api/v1/flows/orders/triggers/hook", json={"enabled": False})
        off = await client.post(f"/api/v1/hooks/{new_token}", json={"id": 1})
        answers["switched off"] = off.status_code
        again = await client.put("/api/v1/flows/orders/triggers/hook", json={"enabled": True})
        answers["same URL when on again"] = again.json()["url"].endswith(new_token)
        return answers, off.json()

    answers, off = scenario(project, monkeypatch, steps)
    assert answers == {"unknown": 404, "old after new URL": 404, "new": 202, "switched off": 404,
                       "same URL when on again": True}
    assert off == {"error": "Not found."}  # says nothing about the trigger


def test_get_only_when_allowed(project, started, monkeypatch):
    write_flow(project, inputs_yaml="    inputs:\n      order: '{{ query.id }}'\n")

    async def steps(client, service, token):
        return (await client.get(f"/api/v1/hooks/{token}?id=7")).status_code

    assert scenario(project, monkeypatch, steps) == 405
    write_flow(project, "    webhook: {get: true}\n", "    inputs:\n      order: '{{ query.id }}'\n")
    assert scenario(project, monkeypatch, steps) == 202 and started == [{"order": "7"}]


def test_signatures(project, started, monkeypatch):
    project.env_vars = {"SHOP_SECRET": "s3cret"}
    write_flow(project, "    webhook:\n      signature_header: X-Hub-Signature-256\n      signature_secret: SHOP_SECRET\n")
    body = json.dumps({"id": 1}).encode()
    good = "sha256=" + hmac.new(b"s3cret", body, hashlib.sha256).hexdigest()

    async def steps(client, service, token):
        url = f"/api/v1/hooks/{token}"
        headers = {"Content-Type": "application/json"}
        return [(await client.post(url, content=body, headers={**headers, "X-Hub-Signature-256": sig})).status_code
                for sig in (good, "sha256=00", "", "sha256=ä".encode("latin-1"))]

    # A header with other than ASCII letters is a wrong signature too, not a server error
    assert scenario(project, monkeypatch, steps) == [202, 401, 401, 401] and len(started) == 1


def test_a_repeated_delivery_starts_one_run(project, started, monkeypatch):
    write_flow(project, "    webhook:\n      once_per: \"headers['x-delivery']\"\n")

    async def steps(client, service, token):
        url = f"/api/v1/hooks/{token}"
        first = await client.post(url, json={"id": 1}, headers={"X-Delivery": "abc"})
        repeated = await client.post(url, json={"id": 1}, headers={"X-Delivery": "abc"})
        other = await client.post(url, json={"id": 2}, headers={"X-Delivery": "def"})
        return first.status_code, repeated.json(), other.status_code

    first, repeated, other = scenario(project, monkeypatch, steps)
    assert first == 202 and repeated["duplicate"] is True and other == 202 and len(started) == 2


def test_limits(project, started, monkeypatch):
    monkeypatch.setattr(trigger_webhook, "RATE_PER_MINUTE", 2)
    monkeypatch.setattr(trigger_webhook, "MAX_BODY_BYTES", 100)
    write_flow(project)

    async def steps(client, service, token):
        url = f"/api/v1/hooks/{token}"
        too_big = (await client.post(url, content=b"x" * 200)).status_code
        codes = [(await client.post(url, json={"id": n})).status_code for n in range(3)]
        return too_big, codes

    too_big, codes = scenario(project, monkeypatch, steps)
    assert too_big == 413 and codes == [202, 202, 429]


def test_inputs_that_do_not_fit_the_request(project, started, monkeypatch):
    write_flow(project)

    async def steps(client, service, token):
        return await client.post(f"/api/v1/hooks/{token}", json={"other": 1})

    answer = scenario(project, monkeypatch, steps)
    assert answer.status_code == 422 and answer.json()["outcome"] == "failed" and "body.id" in answer.json()["reason"]
    assert started == []


def test_credentials_are_not_handed_to_the_flow():
    scope = trigger_webhook.context({}, "", {}, {"authorization": "Bearer x", "cookie": "c", "x-api-key": "k",
                                                 "x-github-event": "push"})
    assert scope["headers"] == {"x-github-event": "push"}


def test_fire_now_sends_the_example(project, started, monkeypatch):
    write_flow(project, "    webhook:\n      example: {id: 42, customer: {name: Test}}\n", BOTH)
    info = asyncio.run(TriggerService().fire_now(project, "orders", "hook"))
    assert info.outcome == "started" and info.manual and started == [{"order": 42, "customer": "Test"}]


def test_the_url_and_the_access_log(monkeypatch):
    monkeypatch.setattr(settings, "PUBLIC_URL", "https://vaf.example.com/")
    assert trigger_webhook.url("tok") == "https://vaf.example.com/api/v1/hooks/tok"
    monkeypatch.setattr(settings, "PUBLIC_URL", "")
    assert trigger_webhook.url("tok").endswith("/api/v1/hooks/tok")
    record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                               ("127.0.0.1", "POST", "/api/v1/hooks/SECRETTOKEN?x=1", "1.1", 202), None)
    trigger_webhook.MaskHookTokens().filter(record)
    assert "SECRETTOKEN" not in record.getMessage() and "/api/v1/hooks/***?x=1" in record.getMessage()
