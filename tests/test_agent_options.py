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
    files = [path for folder in folders for path in sorted(folder.glob("*.md"))]
    assert len(files) > 10
    missing = [path.name for path in files if not agent_loader.load_from_file(path).options.num_ctx]
    assert not missing, f"Set options: num_ctx in {missing}"


def test_a_new_agent_file_shows_its_context_size(tmp_path):
    path = tmp_path / "helper.md"
    path.write_text(new_agent_text("helper"), encoding="utf-8")
    assert agent_loader.load_from_file(path).options.model_dump(exclude_none=True) == {"num_ctx": 16384}
