"""
Visual Agent Forge - Configuration
==================================
VAF has two levels of configuration:

1. App settings (this file): where VAF keeps its data, default models,
   Ollama host, timeouts. Defaults are below; each can be overridden with
   an environment variable ``VAF_<NAME>`` (e.g. ``VAF_DEFAULT_MODEL``) in
   the shell or in ``~/VisualAgentForge/.env``. Ollama's own ``OLLAMA_HOST``
   is used as is, so the ollama library and VAF always talk to the same
   server.

2. Project settings: credentials and rules of one project (IMAP, SMTP, API
   keys, cloud models, local hosts) in ``<project>/.env``. Tools read them
   with ``project.get_env(NAME)``; every name is documented in the project
   template's ``.env.example`` (a test checks that no name is missing).
   Lookup order: ``<project>/.env`` → ``~/VisualAgentForge/.env`` → shell
   environment → ``~/.env``.

Add new app settings here, new project settings to ``.env.example``; do not
read ``os.environ`` elsewhere.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PACKAGE_DIR = Path(__file__).resolve().parent


def _default_vaf_dir() -> Path:
    return Path(os.environ.get("VAF_DIR") or Path.home() / "VisualAgentForge").expanduser()


def load_app_env() -> None:
    """Loads ~/.env (does not override the shell), then
    ~/VisualAgentForge/.env (overrides it) into the process environment.
    Project .env files are not loaded here (see ProjectContext.get_env)."""
    home_env = Path.home() / ".env"
    if home_env.is_file():
        load_dotenv(home_env, override=False)
    app_env = _default_vaf_dir() / ".env"
    if app_env.is_file():
        load_dotenv(app_env, override=True)


load_app_env()


class Settings(BaseSettings):
    """App settings; override with VAF_<NAME> environment variables."""

    model_config = SettingsConfigDict(env_prefix="VAF_", extra="ignore")

    # --- where VAF keeps its data ------------------------------------------
    DIR: Path = Field(default_factory=_default_vaf_dir, description="Data folder (projects, keys, logs)")

    # --- servers -------------------------------------------------------------
    OLLAMA_HOST: str = Field(
        default="http://localhost:11434",
        validation_alias=AliasChoices("OLLAMA_HOST", "VAF_OLLAMA_HOST"),
        description="Ollama server; the same variable the ollama library uses",
    )
    API_URL: str = Field(
        default="http://localhost:8000", description="VAF REST API as seen by the UI"
    )
    PUBLIC_URL: str = Field(
        default="",
        description="The address senders outside this computer reach VAF at (a tunnel or reverse proxy, "
        "e.g. https://vaf.example.com); webhook URLs are shown with it. Empty: VAF_API_URL",
    )
    HOST: str = Field(
        default="localhost",
        description="Where the server listens: 'localhost' (127.0.0.1 and ::1, this computer only), or "
        "addresses separated by commas, e.g. '::' or '0.0.0.0' for the network. The UI has no login: "
        "whoever reaches it controls VAF",
    )
    API_KEY: str | None = Field(
        default=None, description="Project key the UI imports on its first start (optional)"
    )
    ENV: str = Field(default="production", description="'development' starts uvicorn with --reload")
    ACCESS_LOG: bool = Field(
        default=False,
        description="One console line per HTTP request (uvicorn's access log), e.g. to follow other apps "
        "using the API; off because the UI polls every few seconds",
    )
    ROUTER_CONFIG: str = Field(
        default="",
        description="The VAF Router's file (e.g. ~/VisualAgentForge/router.toml): VAF starts the router "
        "with it and stops it at the end; point OLLAMA_HOST at the router's listen address. Empty: no router",
    )

    # --- models ----------------------------------------------------------------
    # One model for both: consistent tool calls in tests, sees images, small
    # enough for local use; users pull a single model
    DEFAULT_MODEL: str = "gemma4:12b"  # agents with `model: default`
    # Agents with `model: default-vision`; unset: the default model (read
    # DEFAULT_VISION_MODEL, which resolves that)
    VISION_MODEL_SETTING: str = Field(
        default="",
        validation_alias=AliasChoices("VAF_DEFAULT_VISION_MODEL"),
        description="Model for `model: default-vision` (the image analyzer); empty: VAF_DEFAULT_MODEL",
    )
    # vaf_builder and vaf_flow_writer (`model: default-builder`): writing flows asks more of a
    # model than running them (measured with `vaf bench-build`); unset: the
    # default model (read BUILDER_MODEL, which resolves that)
    BUILDER_MODEL_SETTING: str = Field(
        default="",
        validation_alias=AliasChoices("VAF_BUILDER_MODEL"),
        description="Model for `model: default-builder` (vaf_builder and vaf_flow_writer, which write flows, agents and tasks); "
        "empty: VAF_DEFAULT_MODEL",
    )
    DEFAULT_MAX_TOOL_TURNS: int = 10
    DEFAULT_CONTEXT: int = Field(
        default=32768, ge=2048,
        description="Context size (num_ctx) of agents with `num_ctx: default` and of reranking with the chat "
        "model: one size for all, because Ollama reloads a model whose num_ctx changes (seconds per switch)",
    )
    # Earlier turns of a session the model gets, at least (older ones:
    # session_history tools); the window moves this many turns at once, so it
    # holds up to twice as many less one, and Ollama's cache holds between steps
    HISTORY_TURNS: int = 5
    HISTORY_CONTEXT_SHARE: float = Field(
        default=0.5, gt=0, le=0.9,
        description="Share of an agent's num_ctx the earlier turns may fill before their tool results are "
        "shortened to outlines, oldest turn first; the rest is for the system prompt, the tools and the new turn",
    )
    DEFAULT_EMBEDDINGS_MODEL: str = "qwen3-embedding:4b"
    RERANK_MODEL_SETTING: str = Field(
        default="",
        validation_alias=AliasChoices("VAF_RERANK_MODEL"),
        description="Model that reranks knowledge search hits (the Rerank switch in the Knowledge search); "
        "empty: VAF_DEFAULT_MODEL",
    )
    RERANKER_MODEL: str = Field(
        default="",
        validation_alias=AliasChoices("VAF_RERANKER_MODEL"),
        description="A dedicated reranking model for the 'reranker' way of reranking (e.g. a Qwen3-Reranker "
        "GGUF pulled into Ollama): scores each passage by the probability of 'yes'",
    )
    # 10: on the Raumfahrt set the reranker read 10 instead of 20 hits at half
    # the time (1.2 s instead of 2.5 s per search with Qwen3-Reranker 0.6B)
    # and placed nearly the same (44 instead of 45 of 68 on place 1; 65
    # instead of 64 in the top 5): the search has most answers in its top 10
    RERANK_CANDIDATES: int = Field(
        default=10,
        ge=2,
        le=50,
        validation_alias=AliasChoices("VAF_RERANK_CANDIDATES"),
        description="How many of the search's best hits a reranking reads (fewer: faster)",
    )
    DECISION_MODEL: str = Field(
        default="nimble",
        validation_alias=AliasChoices("VAF_DECISION_MODEL"),
        description="Model of the flows' decision steps (Ollama System One, Ollama v0.35 or later); "
        "a step's 'model' overrides it",
    )
    # Fusion measured on both test sets (tests/data): k 5 and the keyword side
    # at 0.5 put the most answers on place 1 (Raumfahrt 36/68 instead of
    # 33/68, MRR 0.68 instead of 0.63; Hybride Suche 6/8, MRR 0.85 instead
    # of 0.72), and the questions made for the keyword side (codes,
    # passwords) stayed first. With k 60 places count nearly alike, so a
    # chunk both sides find lower beat one side's clear first
    KNOWLEDGE_KEYWORD_WEIGHT: float = Field(
        default=0.5,
        ge=0.0,
        validation_alias=AliasChoices("VAF_KNOWLEDGE_KEYWORD_WEIGHT"),
        description="Weight of the keyword side (full text) in the knowledge search's rank fusion; the "
        "meaning side (vectors) counts 1. `vaf knowledge eval --keyword-weights 0.75,0.5` measures others",
    )
    # Reranking costs a model call per search (seconds); it put the most
    # answers on place 1 in the test sets (Raumfahrt 53/68, 66 in the top 5)
    KNOWLEDGE_RERANK: Literal["off", "model", "decision", "reranker"] = Field(
        default="off",
        validation_alias=AliasChoices("VAF_KNOWLEDGE_RERANK"),
        description="Whether the agents' knowledge_search reranks its hits: off, model (the chat model scores "
        "the best VAF_RERANK_CANDIDATES hits, VAF_RERANK_MODEL), decision (System One, VAF_DECISION_MODEL) or reranker (a dedicated "
        "reranking model, VAF_RERANKER_MODEL); also the Knowledge view's preset",
    )
    KNOWLEDGE_RRF_K: int = Field(
        default=5,
        ge=1,
        validation_alias=AliasChoices("VAF_KNOWLEDGE_RRF_K"),
        description="k of the knowledge search's rank fusion (a place counts 1/(k + place)): smaller lets a "
        "side's first places count more against chunks both sides find lower. `vaf knowledge eval --rrf-k "
        "10,20` measures others",
    )
    # Smaller chunks keep one topic per vector: a fact in a 400-token chunk
    # about something else was found by keywords only (tested on German
    # Wikipedia articles and a novel; 260/320 with reranking was the most
    # reliable). Each file records the setting it was cut with: after a
    # change the next index update takes the files again.
    DEFAULT_CHUNK_TOKENS: int = 260
    DEFAULT_CHUNK_MAX_TOKENS: int = 320
    # Where a chunk ends only because it is full (not at a heading), the
    # next one can start with the last sentences of it. Off: measured on
    # three Wikipedia articles without headings (tests/data/raumfahrt), 80
    # tokens made 23 % more chunks and the search worse (top 5 26 -> 23 of
    # 28): the repeated sentences crowd out the answer on both sides
    DEFAULT_CHUNK_OVERLAP_TOKENS: int = 0
    DEFAULT_SNIPPET_LENGTH: int = 300

    # --- behaviour -------------------------------------------------------------
    APPROVAL_TIMEOUT_SECONDS: int = Field(
        default=30 * 60, description="How long a tool call waits for approval before it is denied"
    )
    MAX_PARALLEL_JOBS: int = Field(
        default=4, ge=1,
        description="Agent turns (chat, flow steps, tasks) running at once; more wait in order. "
        "A sub-agent runs in its caller's place",
    )

    # --- package files and project layout (not meant to be changed) ------------
    TEMPLATES_DIR: Path = PACKAGE_DIR / "templates" / "project_template"
    FORGE_DIRNAME: str = ".forge"
    DB_DIRNAME: str = "db"
    DB_NAME: str = "forge.db"
    WORKBENCH_DIRNAME: str = "workbench"
    AGENTS_DIRNAME: str = "agents"
    KNOWLEDGE_DIRNAME: str = "knowledge"
    SKILLS_DIRNAME: str = "skills"
    TASKS_DIRNAME: str = "tasks"
    FLOWS_DIRNAME: str = "flows"
    SCRIPTS_DIRNAME: str = "scripts"
    # Questions with known answers for `vaf knowledge eval`, in the project folder
    KNOWLEDGE_EVAL_FILE: str = "knowledge_eval.yaml"
    EVALS_DIRNAME: str = "evals"  # results, in .forge/
    BENCH_DIRNAME: str = "bench"  # results of vaf bench, in the data folder

    @property
    def DEFAULT_VISION_MODEL(self) -> str:
        """The vision model: its own setting, else the default model, so
        setting VAF_DEFAULT_MODEL alone changes both."""
        return self.VISION_MODEL_SETTING.strip() or self.DEFAULT_MODEL

    @DEFAULT_VISION_MODEL.setter
    def DEFAULT_VISION_MODEL(self, value: str) -> None:
        # The default model itself means "follow it" (stays so when it changes)
        self.VISION_MODEL_SETTING = "" if (value or "").strip() == self.DEFAULT_MODEL else (value or "")

    @property
    def BUILDER_MODEL(self) -> str:
        """The builder's model: its own setting, else the default model."""
        return self.BUILDER_MODEL_SETTING.strip() or self.DEFAULT_MODEL

    @BUILDER_MODEL.setter
    def BUILDER_MODEL(self, value: str) -> None:
        # The default model itself means "follow it", as for the vision model
        self.BUILDER_MODEL_SETTING = "" if (value or "").strip() == self.DEFAULT_MODEL else (value or "")

    @property
    def rerank_model(self) -> str:
        """The model that reranks knowledge search hits: its own setting,
        else the default model."""
        return self.RERANK_MODEL_SETTING.strip() or self.DEFAULT_MODEL

    # --- derived from DIR ----------------------------------------------------------
    @property
    def VAF_DIR(self) -> Path:
        return self.DIR

    @property
    def PROJECTS_DIR(self) -> Path:
        return self.DIR / "projects"

    @property
    def PROJECTS_JSON(self) -> Path:
        """Registered projects with API key hashes (backend)."""
        return self.DIR / "projects.json"

    @property
    def PROJECT_KEYS_JSON(self) -> Path:
        """API keys of the projects, for the UI."""
        return self.DIR / "project_keys.json"

    @property
    def STORAGE_SECRET_FILE(self) -> Path:
        """Signs the UI's browser storage cookie; made once per install."""
        return self.DIR / "storage_secret"

    @property
    def TYPST_PACKAGE_CACHE(self) -> Path:
        """Typst packages (@preview/...) downloaded by render_typst, shared
        by all projects: fetched once, then used offline."""
        return self.DIR / "cache" / "typst-packages"

    @property
    def LOG_FILE(self) -> Path:
        return self.DIR / "log" / "vaf.log"

    @property
    def OLLAMA_URL(self) -> str:
        """OLLAMA_HOST as a URL: Ollama also accepts '0.0.0.0:11434' or 'host'."""
        host = self.OLLAMA_HOST.strip().rstrip("/")
        if "://" not in host:
            host = f"http://{host}"
        scheme, rest = host.split("://", 1)
        if rest.startswith("0.0.0.0"):
            rest = "localhost" + rest[len("0.0.0.0"):]
        if ":" not in rest.rsplit("]", 1)[-1]:
            rest += ":11434"
        return f"{scheme}://{rest}"


# Global singleton
settings = Settings()


APP_ENV_EXAMPLE = PACKAGE_DIR / "templates" / "app.env.example"


def write_env_example() -> Path:
    """Writes every app setting with its default, by topic, to
    <data folder>/.env.example, next to the .env a user edits: rewritten at
    each start, so it shows the installed version's settings and defaults."""
    target = settings.DIR / ".env.example"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(APP_ENV_EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    return target
