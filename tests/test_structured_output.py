"""Answers in a JSON shape (a task's output_schema, or "json"): what the
ReAct orchestrator sends to Ollama and what comes back.

Today a second call ("Phase 2") turns the first answer into JSON. The tests
marked xfail describe what that call misses (a prompt nobody sees, two calls
where one would do, tool results it never gets); they are strict, so they
fail once the rework fixes them and have to be turned into plain tests."""

import pytest

from visual_agent_forge.backend.forge.ollama_agent.react_orchestrator import ReActOrchestrator
from visual_agent_forge.backend.forge.ollama_agent.stream_sequencer import StreamSequencer
from visual_agent_forge.backend.forge.tools import ToolExecutor, ollama_tool

SCHEMA = {"type": "object", "properties": {"city": {"type": "string"}, "degrees": {"type": "number"}},
          "required": ["city", "degrees"]}


@ollama_tool()
def weather(city: str) -> str:
    """Looks up the weather of a city (test tool)."""
    return f"{city}: 12 degrees, light rain"


class ScriptedClient:
    """Answers each chat() with the next scripted reply: a list of tool
    calls, a text, or (text, thinking). Streams when asked to, like Ollama;
    a call with stream=False gets one response. Records every call."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def chat(self, **kwargs):
        self.calls.append({**kwargs, "messages": [dict(m) for m in kwargs["messages"]]})
        reply = self.replies.pop(0) if self.replies else "done"
        if isinstance(reply, list):
            message = {"tool_calls": reply}
        elif isinstance(reply, tuple):
            message = {"content": reply[0], "thinking": reply[1]}
        else:
            message = {"content": reply}
        response = {"message": message, "done": True, "eval_count": 5, "prompt_eval_count": 50}
        return iter([response]) if kwargs.get("stream") else response


def run(replies, response_format=SCHEMA, tools=True, max_tool_turns=4, system="You report the weather."):
    orchestrator = ReActOrchestrator(
        model="m", system_instructions=system, max_tool_turns=max_tool_turns,
        tool_executor=ToolExecutor([weather], context={}) if tools else None,
        response_format=response_format)
    orchestrator.client = ScriptedClient(replies)
    sequencer, events = StreamSequencer(), []
    stream = orchestrator.run_turn_stream(0, [{"role": "user", "content": "Weather in Kiel?"}])
    try:
        while True:
            event = next(stream)
            events.append(event)
            sequencer.consume(event)
    except StopIteration as stop:
        history, telemetry = stop.value
    return orchestrator.client, events, sequencer.finalize(), history, telemetry


def call(city):
    return {"function": {"name": "weather", "arguments": {"city": city}}}


# --- what holds today and after the rework --------------------------------------------

def test_the_answer_is_the_json_without_code_fences():
    client, _, steps, history, _ = run(["Kiel has 12 degrees.", '```json\n{"city": "Kiel", "degrees": 12}\n```'],
                                       tools=False)
    assert steps[-1] == {"type": "content", "content": '{"city": "Kiel", "degrees": 12}'}
    assert history[-1] == {"role": "assistant", "content": '{"city": "Kiel", "degrees": 12}'}


def test_only_the_json_is_shown_not_the_draft_before_it():
    _, events, _, _, _ = run(["Kiel has 12 degrees, I think.", '{"city": "Kiel", "degrees": 12}'], tools=False)
    shown = [e.content_delta for e in events if e.content_delta]
    assert shown == ['{"city": "Kiel", "degrees": 12}']


def test_the_json_call_gets_the_schema_and_no_thinking():
    client, _, _, _, _ = run(["Kiel has 12 degrees.", '{"city": "Kiel", "degrees": 12}'], tools=False)
    json_call = client.calls[-1]
    assert json_call["format"] == SCHEMA and json_call["think"] is False


def test_format_json_without_schema_is_passed_as_is():
    client, _, steps, _, _ = run(["Kiel, 12.", '{"city": "Kiel"}'], response_format="json", tools=False)
    assert client.calls[-1]["format"] == "json" and steps[-1]["content"] == '{"city": "Kiel"}'


def test_a_tool_round_then_the_json():
    client, events, steps, history, telemetry = run(
        [[call("Kiel")], "Kiel: 12 degrees, light rain.", '{"city": "Kiel", "degrees": 12}'])
    assert [s["type"] for s in steps] == ["tool", "content"]
    assert steps[0]["name"] == "weather" and "12 degrees" in str(steps[0]["result"])
    assert steps[-1]["content"] == '{"city": "Kiel", "degrees": 12}'
    # The session keeps the tool round and the JSON as the answer
    assert [m["role"] for m in history] == ["user", "assistant", "tool", "assistant"]
    assert history[-1]["content"] == '{"city": "Kiel", "degrees": 12}'
    # Every call is measured
    assert len([p for p in telemetry.phases if p.phase_type.value == "agent_reasoning"]) == len(client.calls)


def test_without_response_format_there_is_no_json_call():
    client, events, steps, _, _ = run(["Kiel has 12 degrees."], response_format=None, tools=False)
    assert len(client.calls) == 1 and "format" not in client.calls[0]
    assert steps[-1] == {"type": "content", "content": "Kiel has 12 degrees."}


# --- today's Phase 2, as it is ----------------------------------------------------------
# The first answer is not kept for it (with a response_format the final
# assistant message is not appended), so its "Extracted Facts" are whatever
# came last: the question itself, or the last tool result.

def test_today_the_json_comes_from_a_second_call_that_never_sees_the_answer():
    client, _, _, _, _ = run(["Kiel has 12 degrees.", '{"city": "Kiel", "degrees": 12}'], tools=False)
    assert len(client.calls) == 2
    first, second = client.calls
    assert first["stream"] is True and "format" not in first
    assert second["stream"] is False
    # Its facts are the question, not the answer "Kiel has 12 degrees."
    assert second["messages"][-1]["content"] == "Task: Weather in Kiel?\n\nExtracted Facts:\nWeather in Kiel?"


def test_today_with_tools_the_json_call_gets_only_the_last_tool_result():
    client, _, _, _, _ = run([[call("Kiel")], [call("Hamburg")], "Kiel 12, Hamburg 12.",
                              '{"city": "Kiel", "degrees": 12}'])
    facts = client.calls[-1]["messages"][-1]["content"].split("Extracted Facts:\n")[1]
    assert facts == "Hamburg: 12 degrees, light rain"


# --- what the rework is to change (strict xfail: flips once it is done) ------------------

@pytest.mark.xfail(strict=True, reason="Phase 2 sends a system prompt of its own that no file or page shows")
def test_no_prompt_the_user_cannot_see():
    client, _, _, _, _ = run(["Kiel has 12 degrees.", '{"city": "Kiel", "degrees": 12}'], tools=False)
    for sent in client.calls:
        system = [m["content"] for m in sent["messages"] if m["role"] == "system"]
        assert system == ["You report the weather."]


@pytest.mark.xfail(strict=True, reason="an agent without tools answers twice: text, then JSON")
def test_an_agent_without_tools_answers_in_one_call():
    client, _, steps, _, _ = run(['{"city": "Kiel", "degrees": 12}'], tools=False)
    assert len(client.calls) == 1 and client.calls[0]["format"] == SCHEMA
    assert steps[-1]["content"] == '{"city": "Kiel", "degrees": 12}'


@pytest.mark.xfail(strict=True, reason="Phase 2 never sees the model's answer from the loop")
def test_the_json_call_sees_the_answer():
    client, _, _, _, _ = run(["Kiel has 12 degrees.", '{"city": "Kiel", "degrees": 12}'], tools=False)
    seen = " ".join(str(m.get("content")) for m in client.calls[-1]["messages"])
    assert "Kiel has 12 degrees." in seen


@pytest.mark.xfail(strict=True, reason="Phase 2 sees at most the last tool result")
def test_the_json_call_sees_every_tool_result():
    client, _, _, _, _ = run([[call("Kiel")], [call("Hamburg")], "Done.", '{"city": "Kiel", "degrees": 12}'])
    seen = " ".join(str(m.get("content")) for m in client.calls[-1]["messages"])
    assert "Kiel: 12 degrees" in seen and "Hamburg: 12 degrees" in seen
