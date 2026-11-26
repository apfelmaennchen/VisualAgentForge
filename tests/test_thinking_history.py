"""include_thinking_history: auto decides by the model's family (gemma4
leaves earlier thinking out, other models keep it for Ollama's cache); a
value in the agent file wins. Most agents name `model: default`, so a fixed
value would be wrong once the default model changes."""

import pytest

from visual_agent_forge.backend.core import agent_loader
from visual_agent_forge.backend.forge.ollama_agent import thinking_history


@pytest.fixture
def families(monkeypatch):
    known = {"gemma4:26b": "gemma4", "qwen3.8:27b": "qwen35", "inkling-2-mini": "inkling2_loop"}
    monkeypatch.setattr(thinking_history, "model_family", lambda model: known.get(model, ""))


@pytest.mark.parametrize("setting, model, expected", [
    ("auto", "gemma4:26b", (False, "left out (auto: gemma4 family)")),
    ("auto", "qwen3.8:27b", (True, "kept (auto: qwen35 family)")),
    ("auto", "inkling-2-mini", (True, "kept (auto: inkling2_loop family)")),
    ("auto", "something-new", (True, "kept (auto: unknown family)")),
    (True, "gemma4:26b", (True, "kept")),
    (False, "qwen3.8:27b", (False, "left out")),
])
def test_auto_by_family_and_the_file_wins(families, setting, model, expected):
    assert thinking_history.resolve(setting, model) == expected


def test_without_ollama_the_name_stands_in_for_the_family(monkeypatch):
    def refused(*args, **kwargs):
        raise thinking_history.httpx.ConnectError("refused")

    monkeypatch.setattr(thinking_history.httpx, "post", refused)
    monkeypatch.setattr(thinking_history, "_families", {})
    assert thinking_history.model_family("hf.co/someone/gemma4-26b:q4") == "gemma4-26b"
    assert thinking_history.resolve("auto", "gemma4:e4b") == (False, "left out (auto: gemma4 family)")


def test_an_agent_file_without_the_field_is_auto():
    agent = agent_loader.load_from_text("---\nname: a\nmodel: default\n---\nHi\n", "a")
    assert agent.include_thinking_history == "auto"
    agent = agent_loader.load_from_text("---\nname: a\ninclude_thinking_history: true\n---\nHi\n", "a")
    assert agent.include_thinking_history is True
