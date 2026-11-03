"""Answers in a JSON shape (a task's output_schema, or "json"): what the
ReAct orchestrator sends to Ollama and what comes back.

Without tools one call answers in the format. After a tool loop the same
conversation goes on with the visible FORMAT_REQUEST: the model sees its
answer and every tool result. (It used to be a second call with a prompt of
its own and a fresh context, which never saw the model's answer.)"""

from visual_agent_forge.backend.forge.ollama_agent.react_orchestrator import FORMAT_REQUEST, ReActOrchestrator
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
    client, _, steps, history, _ = run(['```json\n{"city": "Kiel", "degrees": 12}\n```'], tools=False)
    assert steps[-1] == {"type": "content", "content": '{"city": "Kiel", "degrees": 12}'}
    assert history[-1] == {"role": "assistant", "content": '{"city": "Kiel", "degrees": 12}'}


def test_only_the_json_is_shown_not_the_draft_before_it():
    _, events, _, _, _ = run([[call("Kiel")], "Kiel has 12 degrees, I think.", '{"city": "Kiel", "degrees": 12}'])
    shown = [e.content_delta for e in events if e.content_delta]
    assert shown == ['{"city": "Kiel", "degrees": 12}']


def test_format_json_without_schema_is_passed_as_is():
    client, _, steps, _, _ = run(['{"city": "Kiel"}'], response_format="json", tools=False)
    assert client.calls[-1]["format"] == "json" and steps[-1]["content"] == '{"city": "Kiel"}'


def test_without_response_format_there_is_no_format():
    client, events, steps, _, _ = run(["Kiel has 12 degrees."], response_format=None, tools=False)
    assert len(client.calls) == 1 and "format" not in client.calls[0]
    assert steps[-1] == {"type": "content", "content": "Kiel has 12 degrees."}


# --- without tools: one call --------------------------------------------------------------

def test_an_agent_without_tools_answers_in_one_call():
    client, _, steps, history, telemetry = run(['{"city": "Kiel", "degrees": 12}'], tools=False)
    assert len(client.calls) == 1
    only = client.calls[0]
    assert only["format"] == SCHEMA and only["stream"] is True and only["tools"] is None
    assert steps[-1]["content"] == '{"city": "Kiel", "degrees": 12}'
    assert [m["role"] for m in history] == ["user", "assistant"] and len(telemetry.phases) == 1


def test_an_agent_with_max_tool_turns_0_also_answers_in_one_call():
    client, _, _, _, _ = run(['{"city": "Kiel", "degrees": 12}'], max_tool_turns=0)
    assert len(client.calls) == 1 and client.calls[0]["format"] == SCHEMA


def test_its_thinking_setting_stays():
    orchestrator = ReActOrchestrator(model="m", response_format=SCHEMA, options={"think": True})
    orchestrator.client = ScriptedClient([('{"city": "Kiel", "degrees": 12}', "12 degrees in Kiel")])
    stream = orchestrator.run_turn_stream(0, [{"role": "user", "content": "Weather in Kiel?"}])
    for _ in stream:
        pass
    assert orchestrator.client.calls[0]["think"] is True and orchestrator.client.calls[0]["format"] == SCHEMA
    # A parameter of its own, not also an option (Ollama would warn about it)
    assert "think" not in orchestrator.client.calls[0]["options"]


# --- with tools: the loop, then the same conversation with FORMAT_REQUEST -------------------

def test_a_tool_round_then_the_json():
    client, events, steps, history, telemetry = run(
        [[call("Kiel")], "Kiel: 12 degrees, light rain.", '{"city": "Kiel", "degrees": 12}'])
    assert [s["type"] for s in steps] == ["tool", "content"]
    assert steps[0]["name"] == "weather" and "12 degrees" in str(steps[0]["result"])
    assert steps[-1]["content"] == '{"city": "Kiel", "degrees": 12}'
    # The session keeps the tool round and the JSON as the answer
    assert [m["role"] for m in history] == ["user", "assistant", "tool", "assistant"]
    assert history[-1]["content"] == '{"city": "Kiel", "degrees": 12}'
    assert all(m.get("content") != FORMAT_REQUEST for m in history)
    # Every call is measured
    assert len([p for p in telemetry.phases if p.phase_type.value == "agent_reasoning"]) == len(client.calls)


def test_the_json_call_continues_the_conversation():
    client, _, _, _, _ = run([[call("Kiel")], [call("Hamburg")], "Kiel 12, Hamburg 12.",
                              '{"city": "Kiel", "degrees": 12}'])
    loop, json_call = client.calls[-2], client.calls[-1]
    # The loop ran without a format; the last call has it, no tools, no thinking
    assert "format" not in loop
    assert json_call["format"] == SCHEMA and not json_call.get("tools")
    assert json_call["think"] is False and json_call["stream"] is False
    # Same messages as the loop saw, plus the model's answer and the request
    assert json_call["messages"][:len(loop["messages"])] == loop["messages"]
    assert json_call["messages"][-2:] == [{"role": "assistant", "content": "Kiel 12, Hamburg 12."},
                                          {"role": "user", "content": FORMAT_REQUEST}]


def test_no_prompt_the_user_cannot_see():
    """The only system prompt is the agent's; the one extra message is the
    documented FORMAT_REQUEST."""
    client, _, _, _, _ = run([[call("Kiel")], "Kiel has 12 degrees.", '{"city": "Kiel", "degrees": 12}'])
    for sent in client.calls:
        system = [m["content"] for m in sent["messages"] if m["role"] == "system"]
        assert system == ["You report the weather."]


def test_the_json_call_sees_the_answer_and_every_tool_result():
    client, _, _, _, _ = run([[call("Kiel")], [call("Hamburg")], "Both rainy.", '{"city": "Kiel", "degrees": 12}'])
    seen = " ".join(str(m.get("content")) for m in client.calls[-1]["messages"])
    assert "Both rainy." in seen and "Kiel: 12 degrees" in seen and "Hamburg: 12 degrees" in seen


def test_after_the_tool_limit_the_json_still_follows():
    client, _, steps, _, _ = run([[call("A")], [call("B")], [call("C")], "", '{"city": "A", "degrees": 1}'],
                                 max_tool_turns=2)
    assert client.calls[-1]["format"] == SCHEMA and steps[-1]["content"] == '{"city": "A", "degrees": 1}'
