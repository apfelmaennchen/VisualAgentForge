"""No hidden Ollama options: what an agent runs with stands in its file.
The schema adds nothing, and every agent VAF ships names its context
size (a missing num_ctx would be Ollama's default, often far too small
for tools)."""

from visual_agent_forge.backend.core import agent_loader
from visual_agent_forge.backend.schemas.agent_files import AgentConfig
from visual_agent_forge.config import settings
from visual_agent_forge.frontend.components.definition_files import new_agent_text


def test_the_schema_adds_no_options():
    agent = AgentConfig(name="a", system_prompt="x")
    assert agent.options.model_dump(exclude_none=True) == {}
    agent = AgentConfig(name="a", system_prompt="x", options={"think": False})
    assert agent.options.model_dump(exclude_none=True) == {"think": False}


def test_every_shipped_agent_names_its_context_size():
    folders = [settings.TEMPLATES_DIR / settings.AGENTS_DIRNAME, agent_loader.BUILTIN_AGENTS_DIR]
    files = [path for folder in folders for path in sorted(folder.rglob("*.md"))]
    assert len(files) > 10
    missing = [path.name for path in files if not agent_loader.load_from_file(path).options.num_ctx]
    assert not missing, f"Set options: num_ctx in {missing}"


def test_a_new_agent_file_shows_its_context_size(tmp_path):
    path = tmp_path / "helper.md"
    path.write_text(new_agent_text("helper"), encoding="utf-8")
    assert "num_ctx: default" in path.read_text(encoding="utf-8")
    assert agent_loader.load_from_file(path).options.model_dump(exclude_none=True) == {"num_ctx": settings.DEFAULT_CONTEXT}


def test_every_shipped_agent_uses_the_one_context_size(monkeypatch):
    """Ollama reloads a model whose num_ctx changes: delegating from Trico
    (32k) to an agent with 64k cost a reload each way. VAF_DEFAULT_CONTEXT
    sets the size for all of them. Except the builders (vaf_builder and
    vaf_flow_writer of Build a flow): a changed flow plus its thinking
    filled 32k, and they run seldom and alone, so their reload costs little."""
    import re

    folders = [settings.TEMPLATES_DIR / settings.AGENTS_DIRNAME, agent_loader.BUILTIN_AGENTS_DIR]
    for path in (p for folder in folders for p in folder.rglob("*.md")):
        if path.stem in ("vaf_builder", "vaf_flow_writer"):
            assert agent_loader.load_from_file(path).options.num_ctx == 98304
            continue
        assert re.search(r"^\s+num_ctx: default\s*$", path.read_text(encoding="utf-8"), re.M), path.name
    monkeypatch.setattr(settings, "DEFAULT_CONTEXT", 16384)
    agent = AgentConfig(name="a", system_prompt="x", options={"num_ctx": "default"})
    assert agent.options.num_ctx == 16384
    assert AgentConfig(name="a", system_prompt="x", options={"num_ctx": 8192}).options.num_ctx == 8192
