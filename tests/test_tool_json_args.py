"""Object and list parameters sent as JSON strings (e.g. by qwen:
'params': '{"latitude": 53.5}') are decoded before validation."""

from typing import Any

from visual_agent_forge.backend.forge.tools import ToolExecutor, ollama_tool
from visual_agent_forge.backend.services.approval_service import ApprovalDecision


@ollama_tool()
def request(url: str, params: dict[str, Any] | None = None, ids: list[int] | None = None) -> str:
    """Pretends to call an API."""
    return f"{url} {sorted((params or {}).items())} {ids}"


@ollama_tool()
def echo(text: str) -> str:
    """Returns the text."""
    return text


@ollama_tool(requires_approval=True)
def post(url: str, json_body: dict[str, Any] | list[Any] | None = None) -> str:
    """Pretends to send data."""
    return f"sent {json_body}"


def test_json_strings_become_objects_and_lists():
    executor = ToolExecutor([request])
    result = executor.execute("request", {
        "url": "https://api.open-meteo.com/v1/forecast",
        "params": '{"latitude": 53.5511, "longitude": 9.9937, "current_weather": true}',
        "ids": "[1, 2]",
    })
    assert not result.is_error
    assert result == "https://api.open-meteo.com/v1/forecast [('current_weather', True), ('latitude', 53.5511), ('longitude', 9.9937)] [1, 2]"


def test_strings_stay_strings_and_broken_json_is_reported():
    assert ToolExecutor([echo]).execute("echo", {"text": '{"a": 1}'}) == '{"a": 1}'
    broken = ToolExecutor([request]).execute("request", {"url": "u", "params": "{latitude: 53}"})
    assert broken.is_error and "params" in broken


def test_approval_and_log_see_the_decoded_arguments():
    asked, logged = [], []
    executor = ToolExecutor([post], context={
        "_approve": lambda tool, args, reason=None: asked.append(args) or ApprovalDecision(approved=True, status="approved"),
        "_tool_log": logged.append,
    })
    assert executor.execute("post", {"url": "u", "json_body": '{"name": "Anna"}'}) == "sent {'name': 'Anna'}"
    assert asked == [{"url": "u", "json_body": {"name": "Anna"}}]
    assert logged[0]["args"] == {"url": "u", "json_body": {"name": "Anna"}}
