# src/visual_agent_forge/config.py
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Global application settings and directory configurations."""

    # Core Directories & Paths
    ROOT_PATH: Path = Field(default_factory=lambda: Path(__file__).resolve().parent)
    PACKAGE_DIR: Path = Field(default_factory=lambda: Path(__file__).resolve().parent)
    TEMPLATES_DIR: Path = Field(
        default_factory=lambda: Path(__file__).resolve().parent / "templates" / "project_template"
    )

    # Home & Global Workspace Storage
    HOME_DIR: Path = Field(default_factory=Path.home)
    VAF_DIR: Path = Field(default_factory=lambda: Path.home() / "VisualAgentForge")
    PROJECTS_JSON: Path = Field(default_factory=lambda: Path.home() / "VisualAgentForge" / "projects.json")
    # API keys of the projects, for the UI (the backend keeps only hashes)
    PROJECT_KEYS_JSON: Path = Field(
        default_factory=lambda: Path.home() / "VisualAgentForge" / "project_keys.json"
    )
    PROJECTS_DIR: Path = Field(default_factory=lambda: Path.home() / "VisualAgentForge" / "projects")

    # Ollama Configuration
    DEFAULT_OLLAMA_HOST: str = "http://localhost:11434"
    DEFAULT_MODEL: str = "qwen3.5:9b"

    # Embeddings Configuration
    DEFAULT_EMBEDDINGS_MODEL: str = "qwen3-embedding:4b"
    DEFAULT_EMBEDDINGS_TOKENIZER: str = "Qwen/Qwen3-Embedding-4B"
    DEFAULT_EMBEDDINGS_DIM: int = 2560
    DEFAULT_CHUNK_TOKENS: int = 400
    DEFAULT_CHUNK_MAX_TOKENS: int = 500
    DEFAULT_SNIPPET_LENGTH: int = 300

    # Project Sub-Directory Naming Standards
    FORGE_DIRNAME: str = ".forge"
    DB_DIRNAME: str = "db"
    DB_NAME: str = "forge.db"
    WORKBENCH_DIRNAME: str = "workbench"
    AGENTS_DIRNAME: str = "agents"
    KNOWLEDGE_DIRNAME: str = "knowledge"
    SKILLS_DIRNAME: str = "skills"
    TOOLS_DIRNAME: str = "tools"
    TASKS_DIRNAME: str = "tasks"
    FLOWS_DIRNAME: str = "flows"
    SCRIPTS_DIRNAME: str = "scripts"

    model_config = SettingsConfigDict(env_file="../../.env", extra="ignore")


# Global Singleton Instance
settings = Settings()