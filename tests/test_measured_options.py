"""The options measured for a model as comments in agent files: found for
the agent view's note and `vaf setup`'s hint, and gone once used."""

from visual_agent_forge import measured_options as m
from visual_agent_forge import setup_check
from visual_agent_forge.config import settings

AGENT = """---
name: "x"
model: "default"
options:
  num_ctx: default
  # Measured (docs/reference/model_benchmarks.md): gemma4, the default
  # model, needs nothing here.
  # qwen4 (2026-12-04): thinks at high unless told
  # think: low
  # draft_num_predict: 2
  # (with think: false Qwen's sampling)
  # temperature: 0.7
  # inkling-2-mini (2026-11-26): fastest without thinking
  # think: false
tools: []
---
Prompt with think: low in it.
"""


def test_family_ignores_tag_and_namespace():
    assert m.family("qwen4:latest") == "qwen4"
    assert m.family("gemma4:26b") == "gemma4"
    assert m.family("user/inkling-2-mini:q4") == "inkling-2-mini"


def test_finds_the_commented_lines_of_the_model_only():
    assert m.commented_options(AGENT, "qwen4") == ["think: low", "draft_num_predict: 2", "temperature: 0.7"]
    assert m.commented_options(AGENT, "inkling-2-mini:latest") == ["think: false"]
    assert m.commented_options(AGENT, "gemma4:12b") == []
    assert m.commented_options(AGENT, "mistral") == []


def test_a_used_line_of_the_block_ends_the_note():
    used = AGENT.replace("  # think: low", "  think: low")
    assert m.commented_options(used, "qwen4") == []
    assert m.agent_note(used, "qwen4") is None
    # another model's block is not affected
    assert m.commented_options(used, "inkling-2-mini") == ["think: false"]


def test_agent_note_names_model_and_lines():
    note = m.agent_note(AGENT, "qwen4:latest")
    assert note and "qwen4" in note and "think: low" in note


def test_every_template_agent_has_qwen4_lines():
    for path in (settings.TEMPLATES_DIR / "agents").rglob("*.md"):
        assert m.commented_options(path.read_text(encoding="utf-8"), "qwen4"), path.name


def test_setup_note():
    assert m.setup_note("gemma4:26b") is None
    assert m.setup_note("qwen4").startswith("The agents of a new project carry options measured for qwen4")
    # measured only as the chat agent: the files named
    assert m.setup_note("flint-1.1:latest").startswith("Agents of a new project (vaf_default, vaf_max) carry")
    assert "No options measured for mistral" in m.setup_note("mistral:7b")


def test_choose_models_prints_the_hint(monkeypatch):
    monkeypatch.delenv(setup_check.CLOUD_SETTING, raising=False)
    said: list[str] = []
    setup_check._values("qwen4", "qwen4", "qwen4", "qwen3-embedding:4b", lambda _: "", said.append)
    assert any("measured for qwen4" in line for line in said)
    said.clear()
    setup_check._values("gemma4:12b", "gemma4:12b", "gemma4:12b", "qwen3-embedding:4b", lambda _: "", said.append)
    assert not any("measured" in line for line in said)
