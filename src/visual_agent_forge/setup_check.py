"""
Visual Agent Forge - Setup Check
================================
Is Ollama reachable, and are the models VAF needs installed? Pulls missing
ones with progress. Shared by the launcher (first start), `vaf setup` and
the UI's model banner, so all three agree.

The models come from the app settings: VAF_DEFAULT_MODEL (what agents with
`model: default` use), VAF_DEFAULT_EMBEDDINGS_MODEL (knowledge base) and,
optional, VAF_DEFAULT_VISION_MODEL (`model: default-vision`, the image
analyzer). Nothing is pulled without being asked: models are gigabytes.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable, Iterable, Iterator
from dataclasses import dataclass, field

import httpx

from visual_agent_forge.config import settings
from visual_agent_forge.schemas.models import is_cloud_model

CHECK_TIMEOUT = 5.0


@dataclass
class RequiredModel:
    role: str  # "chat", "embeddings", "vision"
    name: str
    required: bool
    purpose: str
    installed: bool = False

    @property
    def pullable(self) -> bool:
        return not self.installed and not is_cloud_model(self.name)


@dataclass
class SetupStatus:
    ollama_url: str
    reachable: bool
    error: str | None = None
    models: list[RequiredModel] = field(default_factory=list)

    @property
    def missing(self) -> list[RequiredModel]:
        return [m for m in self.models if m.pullable]

    @property
    def missing_required(self) -> list[RequiredModel]:
        return [m for m in self.missing if m.required]

    @property
    def ok(self) -> bool:
        return self.reachable and not self.missing_required


@dataclass
class PullProgress:
    status: str
    completed: int | None = None
    total: int | None = None

    @property
    def fraction(self) -> float | None:
        if self.total:
            return min(1.0, (self.completed or 0) / self.total)
        return None


def required_models() -> list[RequiredModel]:
    """The configured models; one model used for chat and vision (the
    default) is listed, checked and pulled once."""
    chat = RequiredModel("chat", settings.DEFAULT_MODEL, True, "agents with model: default")
    embeddings = RequiredModel("embeddings", settings.DEFAULT_EMBEDDINGS_MODEL, True, "the knowledge base")
    if settings.DEFAULT_VISION_MODEL.strip().lower() == settings.DEFAULT_MODEL.strip().lower():
        chat.role = "chat + vision"
        chat.purpose = "agents with model: default and default-vision"
        return [chat, embeddings]
    vision = RequiredModel("vision", settings.DEFAULT_VISION_MODEL, False,
                           "the image analyzer (model: default-vision)")
    return [chat, embeddings, vision]


def is_installed(name: str, installed: Iterable[str]) -> bool:
    """Ollama lists 'llama3:latest' for a model pulled as 'llama3'."""
    names = {n.lower() for n in installed}
    wanted = name.strip().lower()
    return wanted in names or (":" not in wanted and f"{wanted}:latest" in names)


def _status(reachable: bool, installed: list[str], error: str | None) -> SetupStatus:
    models = required_models()
    for model in models:
        model.installed = is_installed(model.name, installed)
    return SetupStatus(settings.OLLAMA_URL, reachable, error, models)


def _tag_names(payload: dict) -> list[str]:
    return [m.get("model") or m.get("name") for m in payload.get("models", []) if isinstance(m, dict)]


# Last known state, so the log gets one line per change, not one per check
_last_reachable: bool | None = None


def _note(status: SetupStatus) -> SetupStatus:
    global _last_reachable
    if status.reachable != _last_reachable:
        from visual_agent_forge.backend.core.logger import logger

        if status.reachable:
            logger.info(f"Ollama reachable at {status.ollama_url}.")
        else:
            logger.warning(status.error or f"Ollama does not answer at {status.ollama_url}.")
        _last_reachable = status.reachable
    return status


def check(client: httpx.Client | None = None) -> SetupStatus:
    own = client is None
    client = client or httpx.Client(timeout=CHECK_TIMEOUT)
    try:
        response = client.get(f"{settings.OLLAMA_URL}/api/tags")
        response.raise_for_status()
        return _note(_status(True, _tag_names(response.json()), None))
    except (httpx.HTTPError, ValueError) as exc:
        return _note(_status(False, [], f"Ollama does not answer at {settings.OLLAMA_URL} ({exc})."))
    finally:
        if own:
            client.close()


async def check_async(client: httpx.AsyncClient | None = None) -> SetupStatus:
    own = client is None
    client = client or httpx.AsyncClient(timeout=CHECK_TIMEOUT)
    try:
        response = await client.get(f"{settings.OLLAMA_URL}/api/tags")
        response.raise_for_status()
        return _note(_status(True, _tag_names(response.json()), None))
    except (httpx.HTTPError, ValueError) as exc:
        return _note(_status(False, [], f"Ollama does not answer at {settings.OLLAMA_URL} ({exc})."))
    finally:
        if own:
            await client.aclose()


def _progress(line: str) -> PullProgress | None:
    """One line of Ollama's streamed /api/pull answer."""
    if not line.strip():
        return None
    data = json.loads(line)
    if data.get("error"):
        raise RuntimeError(str(data["error"]))
    return PullProgress(str(data.get("status", "")), data.get("completed"), data.get("total"))


def _pull_request(name: str) -> dict:
    # No read timeout: a large layer can take minutes between progress lines
    return {"url": f"{settings.OLLAMA_URL}/api/pull", "json": {"model": name, "stream": True},
            "timeout": httpx.Timeout(CHECK_TIMEOUT, read=None)}


def pull(name: str, client: httpx.Client | None = None) -> Iterator[PullProgress]:
    """Pulls a model; yields progress, raises RuntimeError on failure."""
    own = client is None
    client = client or httpx.Client()
    try:
        with client.stream("POST", **_pull_request(name)) as response:
            if response.status_code >= 400:
                response.read()
                raise RuntimeError(f"Pull of '{name}' failed: HTTP {response.status_code} {response.text[:200]}")
            for line in response.iter_lines():
                progress = _progress(line)
                if progress:
                    yield progress
    except httpx.HTTPError as exc:
        raise RuntimeError(f"Pull of '{name}' failed: {exc}") from exc
    finally:
        if own:
            client.close()


async def pull_async(name: str, client: httpx.AsyncClient | None = None) -> AsyncIterator[PullProgress]:
    own = client is None
    client = client or httpx.AsyncClient()
    try:
        async with client.stream("POST", **_pull_request(name)) as response:
            if response.status_code >= 400:
                await response.aread()
                raise RuntimeError(f"Pull of '{name}' failed: HTTP {response.status_code} {response.text[:200]}")
            async for line in response.aiter_lines():
                progress = _progress(line)
                if progress:
                    yield progress
    except httpx.HTTPError as exc:
        raise RuntimeError(f"Pull of '{name}' failed: {exc}") from exc
    finally:
        if own:
            await client.aclose()


def format_size(size: int | None) -> str:
    if not size:
        return "?"
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


# --- terminal (launcher and `vaf setup`) --------------------------------------------------


def describe(status: SetupStatus, out: Callable[[str], None] = print) -> None:
    if not status.reachable:
        out(f"⚠️  {status.error}")
        out("   Start Ollama ('ollama serve' or the Ollama app); set OLLAMA_HOST for another machine.")
        return
    for model in status.models:
        mark = "✔" if model.installed else ("☁" if is_cloud_model(model.name) else ("✘" if model.required else "·"))
        extra = "" if model.required else " (optional)"
        out(f"  {mark} {model.name:<28} {model.role} – {model.purpose}{extra}")


def pull_in_terminal(name: str, out: Callable[[str], None] = print,
                     client: httpx.Client | None = None) -> bool:
    """Pulls with a one-line progress display; True on success."""
    last = ""
    try:
        for progress in pull(name, client):
            if progress.fraction is not None:
                line = f"   {name}: {progress.status[:30]:<30} {progress.fraction:4.0%} of {format_size(progress.total)}"
            else:
                line = f"   {name}: {progress.status}"
            if line != last:
                out(line)
                last = line
    except RuntimeError as exc:
        out(f"   ✘ {exc}")
        return False
    out(f"   ✔ {name} installed")
    return True


def first_start(interactive: bool, ask: Callable[[str], str] = input,
                out: Callable[[str], None] = print) -> SetupStatus:
    """What the launcher does before starting VAF: report, and in a terminal
    offer to pull missing models (required ones first, then the optional
    vision model). Silent when the required models are there: a missing
    optional model is not worth a question on every start (`vaf setup
    --with-vision` pulls it). Never blocks the start without being asked."""
    status = check()
    if status.ok:
        return status
    out("Checking Ollama and models:")
    describe(status, out)
    if not status.reachable or not status.missing:
        return status
    if not interactive:
        out("   Missing models: run 'vaf setup' to pull them, or use the Pull button in the UI.")
        return status
    for model in status.missing:
        default = "Y/n" if model.required else "y/N"
        answer = ask(f"Pull {model.name} ({model.role}) now? [{default}] ").strip().lower()
        wanted = answer in ("y", "yes", "j", "ja") or (model.required and answer == "")
        if wanted and pull_in_terminal(model.name, out):
            model.installed = True
    return status
