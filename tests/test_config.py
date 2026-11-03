"""Configuration: app settings in config.py, project settings documented in
the template's .env.example, no environment reads scattered in the code."""

import io
import re
from pathlib import Path

import pytest
from dotenv import dotenv_values

import visual_agent_forge
from visual_agent_forge.backend.forge.tools.http_utils import PRIVATE_HOSTS_SETTING
from visual_agent_forge.config import Settings, settings
from visual_agent_forge.schemas.models import CLOUD_SETTING

SRC = Path(visual_agent_forge.__file__).parent
TEMPLATE = settings.TEMPLATES_DIR
EXAMPLE = (TEMPLATE / ".env.example").read_text(encoding="utf-8")

# Files allowed to read the process environment directly
ENV_READERS = {
    "config.py",  # the app settings
    "backend/schemas/project.py",  # ProjectContext.get_env: project .env, then process env
    "backend/services/flows/script_runner.py",  # PATH etc. for subprocesses
    "setup_check.py",  # whether the models were chosen (the settings cannot tell a default from a choice)
}
_ENV_READ = re.compile(r"os\.getenv\(|os\.environ\.get\(|os\.environ\[")


def _sources():
    for path in SRC.rglob("*.py"):
        yield path.relative_to(SRC).as_posix(), path.read_text(encoding="utf-8")


def _documented(name: str) -> bool:
    return re.search(rf"^#?\s*{re.escape(name)}=", EXAMPLE, re.MULTILINE) is not None


def test_every_project_setting_is_in_env_example():
    names = {CLOUD_SETTING, PRIVATE_HOSTS_SETTING}
    for _, text in _sources():
        names.update(re.findall(r"get_env\(\s*[\"']([A-Z][A-Z0-9_]+)[\"']", text))
    names.discard("MY_SERVICE_API_KEY")  # example in a docstring
    missing = sorted(n for n in names if not _documented(n))
    assert not missing, f"Document these project settings in {TEMPLATE / '.env.example'}: {missing}"


def test_env_example_parses_when_uncommented():
    uncommented = re.sub(r"^# (?=[A-Z][A-Z0-9_]*=)", "", EXAMPLE, flags=re.MULTILINE)
    values = dotenv_values(stream=io.StringIO(uncommented))
    assert values["IMAP_USE_SSL"] == "true"  # inline comments are not part of the value
    assert values["SMTP_SENDER_EMAIL"] == "Anna Example <anna@example.com>"
    assert values["WEATHER_API_KEY_HOSTS"] == "api.openweathermap.org"
    assert dotenv_values(stream=io.StringIO(EXAMPLE)) == {}  # as shipped: nothing set


def test_no_scattered_environment_reads():
    offenders = [name for name, text in _sources() if name not in ENV_READERS and _ENV_READ.search(text)]
    assert not offenders, f"Read settings via visual_agent_forge.config.settings instead: {offenders}"


def test_template_keeps_secrets_and_state_out_of_git():
    ignored = (TEMPLATE / ".gitignore").read_text(encoding="utf-8").split()
    assert ".env" in ignored and ".forge/" in ignored


def test_paths_follow_the_data_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("VAF_DIR", str(tmp_path / "vaf"))
    monkeypatch.setenv("VAF_DEFAULT_MODEL", "llama3.3:70b")
    s = Settings()
    assert s.VAF_DIR == tmp_path / "vaf"
    assert s.PROJECTS_DIR == tmp_path / "vaf" / "projects"
    assert s.PROJECTS_JSON.parent == s.PROJECT_KEYS_JSON.parent == s.LOG_FILE.parent.parent == s.VAF_DIR
    assert s.DEFAULT_MODEL == "llama3.3:70b"


@pytest.mark.parametrize(
    "value, url",
    [
        (None, "http://localhost:11434"),
        ("0.0.0.0:11434", "http://localhost:11434"),
        ("gpu-box", "http://gpu-box:11434"),
        ("https://ollama.example.com/", "https://ollama.example.com:11434"),
        ("http://[::1]:11500", "http://[::1]:11500"),
    ],
)
def test_ollama_host_is_the_ollama_variable(monkeypatch, value, url):
    monkeypatch.delenv("VAF_OLLAMA_HOST", raising=False)
    if value is None:
        monkeypatch.delenv("OLLAMA_HOST", raising=False)
    else:
        monkeypatch.setenv("OLLAMA_HOST", value)
    assert Settings().OLLAMA_URL == url


def test_new_project_gets_template_files_and_an_empty_env(tmp_path, monkeypatch):
    from visual_agent_forge.backend.core.project_loader import create_new_project
    from visual_agent_forge.schemas.projects import CreateProjectRequest

    monkeypatch.setattr(settings, "DIR", tmp_path)
    created = create_new_project(CreateProjectRequest(name="Client Miller", slug="client_miller"))
    project = Path(created.path)
    assert project == tmp_path / "projects" / "client_miller"
    assert (project / ".env.example").read_text(encoding="utf-8") == EXAMPLE
    assert (project / ".gitignore").exists()
    assert dotenv_values(project / ".env") == {}
    assert "client_miller" in (tmp_path / "projects.json").read_text(encoding="utf-8")


# --- model aliases: the example agents run with the configured models ---------------


def test_model_aliases_resolve_to_the_settings(monkeypatch):
    from visual_agent_forge.backend.schemas.agent_files import AgentConfig

    monkeypatch.setattr(settings, "DEFAULT_MODEL", "llama3.3:70b")
    monkeypatch.setattr(settings, "DEFAULT_VISION_MODEL", "qwen2.5vl:7b")
    agent = lambda model: AgentConfig(name="a", model=model, system_prompt="x").model  # noqa: E731
    assert agent("default") == agent("DEFAULT") == agent("") == "llama3.3:70b"
    assert agent("default-vision") == "qwen2.5vl:7b"
    assert agent("gpt-oss:120b-cloud") == "gpt-oss:120b-cloud"
    assert AgentConfig(name="a", system_prompt="x").model == "llama3.3:70b"


def test_the_vision_model_falls_back_to_the_default_model(monkeypatch):
    from visual_agent_forge.config import Settings

    monkeypatch.delenv("VAF_DEFAULT_VISION_MODEL", raising=False)
    monkeypatch.setenv("VAF_DEFAULT_MODEL", "gemma4:31b-cloud")
    assert Settings().DEFAULT_VISION_MODEL == "gemma4:31b-cloud"
    monkeypatch.setenv("VAF_DEFAULT_VISION_MODEL", "qwen2.5vl:7b")
    assert Settings().DEFAULT_VISION_MODEL == "qwen2.5vl:7b"


def test_template_agents_use_the_aliases():
    from visual_agent_forge.frontend.components.frontmatter_document import FrontmatterDocument
    from visual_agent_forge.schemas.models import MODEL_ALIASES

    for path in sorted((TEMPLATE / "agents").rglob("*.md")):
        model = FrontmatterDocument(path.read_text(encoding="utf-8")).get(["model"])
        assert model in MODEL_ALIASES, f"{path.name}: use 'default' or 'default-vision', not '{model}'"


# Layout of the data and project folders: not settings a user changes
LAYOUT = {"TEMPLATES_DIR", "DB_NAME", "KNOWLEDGE_EVAL_FILE"}


def _env_name(name, field) -> str:
    alias = field.validation_alias
    return alias.choices[0] if alias is not None else f"VAF_{name}"


def _shown(name, field) -> str:
    if name == "DIR":
        return "~/VisualAgentForge"
    value = field.default
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value).lower()
    return str(value)


def test_the_app_env_example_shows_every_setting_with_its_default():
    """~/VisualAgentForge/.env.example: a new setting or a changed default
    must show up there."""
    from visual_agent_forge.config import APP_ENV_EXAMPLE

    text = APP_ENV_EXAMPLE.read_text(encoding="utf-8")
    wrong = []
    for name, field in Settings.model_fields.items():
        if name in LAYOUT or name.endswith("_DIRNAME"):
            continue
        line = f"# {_env_name(name, field)}={_shown(name, field)}"
        if not re.search(rf"^{re.escape(line)}$", text, re.MULTILINE):
            wrong.append(line)
    assert not wrong, f"Add or correct these lines in {APP_ENV_EXAMPLE}: {wrong}"
    assert dotenv_values(stream=io.StringIO(text)) == {}  # as shipped: nothing set


def test_the_app_env_example_is_written_into_the_data_folder(tmp_path, monkeypatch):
    from visual_agent_forge.config import APP_ENV_EXAMPLE, write_env_example

    monkeypatch.setattr(settings, "DIR", tmp_path / "vaf")
    (tmp_path / "vaf").mkdir()
    (tmp_path / "vaf" / ".env.example").write_text("old", encoding="utf-8")
    (tmp_path / "vaf" / ".env").write_text("VAF_HISTORY_TURNS=3\n", encoding="utf-8")
    assert write_env_example() == tmp_path / "vaf" / ".env.example"
    assert (tmp_path / "vaf" / ".env.example").read_text(encoding="utf-8") == APP_ENV_EXAMPLE.read_text(encoding="utf-8")
    assert (tmp_path / "vaf" / ".env").read_text(encoding="utf-8") == "VAF_HISTORY_TURNS=3\n"  # untouched
