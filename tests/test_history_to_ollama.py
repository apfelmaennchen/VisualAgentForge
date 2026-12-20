"""The session history goes back to the model as it saw it during the
turn: the tool calls of one round in one assistant message, their results
after it. A history that differs makes Ollama read the whole turn again
instead of taking it from its cache (Strix Halo, gemma4:12b: 12 s for the
first call of the second prompt instead of well under one)."""

from types import SimpleNamespace

from visual_agent_forge.backend.forge.ollama_agent.history_to_ollama_messages import history_to_ollama_messages
from visual_agent_forge.backend.forge.ollama_agent.phase_telemetry import PhaseTelemetry, PhaseType
from visual_agent_forge.backend.forge.ollama_agent.stream_sequencer import StreamSequencer


def tool(name, place, round_):
    return {"type": "tool", "name": name, "args": {"place": place}, "result": f"{place}: 12°", "round": round_}


TURN = [
    {"role": "user", "content": "Weather in Hamburg and Munich?"},
    {"role": "assistant", "steps": [
        {"type": "thinking", "content": "Two cities, two calls."},
        tool("forecast", "Hamburg", 1), tool("forecast", "Munich", 1),
        {"type": "thinking", "content": "Now the date."},
        tool("get_current_datetime", "", 2),
        {"type": "content", "content": "Mild in both."},
    ]},
]


def test_the_calls_of_one_round_are_one_assistant_message():
    messages = history_to_ollama_messages(TURN)
    roles = [m["role"] for m in messages]
    assert roles == ["user", "assistant", "tool", "tool", "assistant", "tool", "assistant"]
    first = messages[1]
    assert [c["function"]["arguments"]["place"] for c in first["tool_calls"]] == ["Hamburg", "Munich"]
    assert first["thinking"] == "Two cities, two calls."
    assert [m["content"] for m in messages[2:4]] == ["Hamburg: 12°", "Munich: 12°"]
    assert messages[4]["thinking"] == "Now the date." and len(messages[4]["tool_calls"]) == 1
    assert messages[-1]["content"] == "Mild in both."


def test_rounds_count_per_turn_and_old_steps_keep_their_shape():
    second = [{"role": "user", "content": "And Berlin?"},
              {"role": "assistant", "steps": [tool("forecast", "Berlin", 1), {"type": "content", "content": "Cool."}]}]
    messages = history_to_ollama_messages(TURN + second)
    berlin = [m for m in messages if m.get("tool_calls") and m["tool_calls"][0]["function"]["arguments"]["place"] == "Berlin"]
    assert len(berlin) == 1 and len(berlin[0]["tool_calls"]) == 1  # not added to turn 1's round 1
    # Steps saved before rounds were recorded: one call per assistant message, as before
    old = [{"role": "assistant", "steps": [{**tool("forecast", "A", 1), "round": None},
                                           {**tool("forecast", "B", 1), "round": None}]}]
    assert [m["role"] for m in history_to_ollama_messages(old)] == ["assistant", "tool", "assistant", "tool"]


def test_include_thinking_history_false_leaves_earlier_thinking_out():
    """gemma4 does better without seeing its earlier thinking; the agent's
    include_thinking_history: false said so, but the history from the
    database kept it."""
    messages = history_to_ollama_messages(TURN, include_thinking=False)
    assert not any("thinking" in m for m in messages)
    assert len(messages[1]["tool_calls"]) == 2  # the round stays one message
    flat = [{"role": "assistant", "content": "x", "thinking": "hmm"}]
    assert "thinking" not in history_to_ollama_messages(flat, include_thinking=False)[0]
    assert history_to_ollama_messages(flat)[0]["thinking"] == "hmm"


def test_the_sequencer_records_the_round_of_each_tool_step():
    sequencer = StreamSequencer()
    reasoning = SimpleNamespace(phase_type=PhaseType.AGENT_REASONING, thinking_delta="plan", content_delta=None,
                                notice=None, tool_call=None,
                                phase_completed=PhaseTelemetry(phase_type=PhaseType.AGENT_REASONING, name="r"))

    def run(name):
        return SimpleNamespace(phase_type=PhaseType.TOOL_EXECUTION, thinking_delta=None, content_delta=None,
                               notice=None, tool_call={"name": name, "args": {}, "result": "ok"},
                               phase_completed=PhaseTelemetry(phase_type=PhaseType.TOOL_EXECUTION, name=name))

    for event in (reasoning, run("a"), run("b"), reasoning, run("c")):
        sequencer.consume(event)
    rounds = [(s["name"], s["round"]) for s in sequencer.steps if s["type"] == "tool"]
    assert rounds == [("a", 1), ("b", 1), ("c", 2)]


def test_tool_results_name_their_tool_in_tool_name():
    """Ollama reads the tool's name from "tool_name"; models whose template
    shows it (muse-glimmer-1.5) failed with 500 "tool message has no name or
    call ID" while VAF sent "name"."""
    results = [m for m in history_to_ollama_messages(TURN) if m["role"] == "tool"]
    assert [m["tool_name"] for m in results] == ["forecast", "forecast", "get_current_datetime"]
    assert not any("name" in m for m in results)
    flat = [{"role": "tool", "content": "12°", "tool_name": "forecast"}]
    assert history_to_ollama_messages(flat) == flat
