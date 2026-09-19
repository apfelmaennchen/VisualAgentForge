from pathlib import Path
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

class ProjectPaths(BaseModel):
    """Typsicherer Container für alle aufgelösten Pfade eines Projekts."""
    project_dir: Path
    forge_dir: Path
    db_dir: Path
    workbench_dir: Path
    agents_dir: Path
    knowledge_dir: Path
    skills_dir: Path
    tools_dir: Path

    def ensure_exists(self) -> "ProjectPaths":
        """Erstellt alle Ordner auf der Festplatte, falls sie nicht existieren."""
        for path in self.__dict__.values():
            if isinstance(path, Path):
                path.mkdir(parents=True, exist_ok=True)
        return self


class Settings(BaseSettings):
    """Globale Anwendungs-Konfiguration."""

    # DIRS & Paths
    ROOT_PATH: Path = Field(default_factory=lambda: Path(__file__).resolve().parent)
    HOME_DIR: Path = Field(default_factory=Path.home)
    VAF_DIR: Path = Field(default_factory=lambda: Path.home() / "VisualAgentForge")
    PROJECTS_JSON: Path = Field(default_factory=lambda: Path.home() / "VisualAgentForge" / "projects.json")
    PROJECTS_DIR: Path = Field(default_factory=lambda: Path.home() / "VisualAgentForge" / "projects")
    # SKILLS_DIR: Path = Field(default_factory=lambda: Path.home() / "VisualAgentForge" / "skills")

    # OLLAMA
    DEFAULT_OLLAMA_HOST: str = "http://localhost:11434"
    DEFAULT_MODEL: str = "qwen3.5:9b" # TODO refactor to DEFAUL_OLLAMA_MODEL

    # EMBEDDINGS
    DEFAULT_EMBEDDINGS_MODEL: str = "qwen3-embedding:4b"
    DEFAULT_EMBEDDINGS_TOKENIZER: str = "Qwen/Qwen3-Embedding-4B"
    DEFAULT_EMBEDDINGS_DIM: int = 2560
    DEFAULT_CHUNK_TOKENS: int = 400
    DEFAULT_CHUNK_MAX_TOKENS: int = 500
    DEFAULT_SNIPPET_LENGTH: int = 300

    # Project folder structure
    FORGE_DIRNAME: str = ".forge"
    DB_DIRNAME: str = "db"
    DB_NAME: str = "forge_db"
    WORKBENCH_DIRNAME: str = "workbench"
    AGENTS_DIRNAME: str = "agents"
    KNOWLEDGE_DIRNAME: str = "knowledge"
    SKILLS_DIRNAME: str = "skills"
    TOOLS_DIRNAME: str = "tools"
    TASKS_DIRNAME: str = "tasks"
    FLOWS_DIRNAME: str = "flows"
    SCRIPTS_DIRNAME: str = "scripts"

    model_config = SettingsConfigDict(env_file="../../.env", extra="ignore")

    # TODO align with project_loader.py
    def get_project_paths(self, project_dir: Path | str) -> ProjectPaths:
        """Erzeugt ein typsicheres ProjectPaths-Objekt für ein bestimmtes Projektverzeichnis."""
        root = Path(project_dir).resolve()
        forge = root / self.FORGE_DIRNAME

        return ProjectPaths(
            project_dir=root,
            forge_dir=forge,
            db_dir=forge / self.DB_DIRNAME,
            workbench_dir=forge / self.WORKBENCH_DIRNAME,
            agents_dir=root / self.AGENTS_DIRNAME,
            knowledge_dir=root / self.KNOWLEDGE_DIRNAME,
            skills_dir=root / self.SKILLS_DIRNAME,
            tools_dir=root / self.TOOLS_DIRNAME,
        )

# Globale Singleton-Instanz
settings = Settings()