"""
Visual Agent Forge - Setup Check
================================
Is Ollama reachable, and are the models VAF needs installed? Pulls missing
ones with progress. Shared by the launcher (first start), `vaf setup` and
the UI's model banner, so all three agree.

The models come from the app settings: VAF_DEFAULT_MODEL (what agents with
`model: default` use), VAF_BUILDER_MODEL (`model: default-builder`, the
agents vaf_builder and vaf_flow_writer), VAF_DEFAULT_EMBEDDINGS_MODEL (knowledge base) and,
optional, VAF_DEFAULT_VISION_MODEL (`model: default-vision`, the image
analyzer). Nothing is pulled without being asked: models are gigabytes.

Decision steps (experimental) need more: Ollama v0.35 or later and a
System One model (VAF_DECISION_MODEL). They are reported by `vaf setup`
only, apart from the models above: the first start, the UI's banner and
the dashboard do not ask for an optional model of many gigabytes.

On the first start in a terminal the launcher asks which models to use
(choose_models): one of three sizes (the models measured for that much GPU
memory, see docs/reference/model_benchmarks.md) or each model by hand, with
the installed ones listed. The memory is the user's to say: reading it is
unreliable across systems (shared memory, the GPU's share of it). The choice goes into ~/VisualAgentForge/.env, so it is asked
once; `vaf setup --models` asks again.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import AsyncIterator, Callable, Iterable, Iterator
from dataclasses import dataclass, field

import httpx

from visual_agent_forge.config import settings
from visual_agent_forge import measured_options
from visual_agent_forge.schemas.models import CLOUD_SETTING, is_cloud_model

CHECK_TIMEOUT = 5.0
DECISION_MIN_VERSION = (0, 35, 0)  # Ollama's /v1/systemone


@dataclass
class RequiredModel:
    role: str  # "chat", "builder", "embeddings", "vision" (or several, joined)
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
    installed: list[str] = field(default_factory=list)  # every model Ollama has
    server_version: str | None = None  # None: the server did not say

    @property
    def decisions(self) -> DecisionSupport:
        return DecisionSupport(settings.DECISION_MODEL, is_installed(settings.DECISION_MODEL, self.installed),
                               self.server_version)

    @property
    def missing(self) -> list[RequiredModel]:
        return [m for m in self.models if m.pullable]

    @property
    def missing_required(self) -> list[RequiredModel]:
        return [m for m in self.missing if m.required]

    @property
    def ok(self) -> bool:
        return self.reachable and not self.missing_required


def parse_version(text: str | None) -> tuple[int, ...] | None:
    """'0.35.1' or '0.35.0-rc1' -> (0, 35, 1); None if it is no version."""
    match = re.match(r"v?(\d+)\.(\d+)(?:\.(\d+))?", (text or "").strip())
    return tuple(int(part or 0) for part in match.groups()) if match else None


@dataclass
class DecisionSupport:
    """What decision steps need: a recent enough server and their model."""

    model: str
    installed: bool
    server_version: str | None

    @property
    def server_ok(self) -> bool | None:
        """None: the version is unknown."""
        version = parse_version(self.server_version)
        return None if version is None else version >= DECISION_MIN_VERSION

    @property
    def ready(self) -> bool:
        return self.installed and self.server_ok is not False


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
    """The configured models; a model with several roles (by default the
    chat model is also the vision and the builder model) is listed,
    checked and pulled once."""
    chat = RequiredModel("chat", settings.DEFAULT_MODEL, True, "agents with model: default")
    models = [chat, RequiredModel("embeddings", settings.DEFAULT_EMBEDDINGS_MODEL, True, "the knowledge base")]
    same = settings.DEFAULT_MODEL.strip().lower()
    for role, name, required, purpose, alias in (
            ("builder", settings.BUILDER_MODEL, True, "vaf_builder and vaf_flow_writer, which write flows (model: default-builder)",
             "default-builder"),
            ("vision", settings.DEFAULT_VISION_MODEL, False, "the image analyzer (model: default-vision)",
             "default-vision")):
        if name.strip().lower() == same:
            chat.role += f" + {role}"
            chat.purpose = chat.purpose.replace("model: default", f"model: default, {alias}", 1)
        else:
            models.append(RequiredModel(role, name, required, purpose))
    return models


def is_installed(name: str, installed: Iterable[str]) -> bool:
    """Ollama lists 'llama3:latest' for a model pulled as 'llama3'."""
    names = {n.lower() for n in installed}
    wanted = name.strip().lower()
    return wanted in names or (":" not in wanted and f"{wanted}:latest" in names)


def _status(reachable: bool, installed: list[str], error: str | None, version: str | None = None) -> SetupStatus:
    models = required_models()
    for model in models:
        model.installed = is_installed(model.name, installed)
    return SetupStatus(settings.OLLAMA_URL, reachable, error, models, list(installed), version)


def _version(payload: dict) -> str | None:
    return str(payload.get("version")) if isinstance(payload, dict) and payload.get("version") else None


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
        version = None
        try:  # older servers may not say; nothing depends on it but decisions
            answer = client.get(f"{settings.OLLAMA_URL}/api/version")
            version = _version(answer.json()) if answer.status_code == 200 else None
        except (httpx.HTTPError, ValueError):
            pass
        return _note(_status(True, _tag_names(response.json()), None, version))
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
        version = None
        try:  # as in check(): the dashboard shows it, nothing else depends on it here
            answer = await client.get(f"{settings.OLLAMA_URL}/api/version")
            version = _version(answer.json()) if answer.status_code == 200 else None
        except (httpx.HTTPError, ValueError):
            pass
        return _note(_status(True, _tag_names(response.json()), None, version))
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
    describe_decisions(status.decisions, out)


def describe_decisions(decisions: DecisionSupport, out: Callable[[str], None] = print) -> None:
    """Decision steps: their model (optional) and whether the server is new
    enough for them."""
    mark = "✔" if decisions.installed else "·"
    out(f"  {mark} {decisions.model:<28} decisions – decision steps in flows (optional, experimental)")
    minimum = ".".join(str(part) for part in DECISION_MIN_VERSION)
    if decisions.server_ok is False:
        out(f"  ⚠️  Ollama v{decisions.server_version} is too old for decision steps: they need v{minimum} or later.")
    elif decisions.installed and decisions.server_ok is None:
        out(f"  ⚠️  The Ollama version is unknown; decision steps need v{minimum} or later.")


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


# --- choosing the models -------------------------------------------------------------

MODEL_SETTINGS = {  # role -> (setting, what it is for)
    "chat": ("VAF_DEFAULT_MODEL", "Chat model: agents with model: default"),
    "builder": ("VAF_BUILDER_MODEL", "Builder model: vaf_builder and vaf_flow_writer, which write flows (model: default-builder)"),
    "vision": ("VAF_DEFAULT_VISION_MODEL", "Vision model: the image analyzer (model: default-vision)"),
    "embeddings": ("VAF_DEFAULT_EMBEDDINGS_MODEL", "Embeddings model: the knowledge base"),
}


# What a role needs (Ollama's capability names) and what to say if it is missing
NEEDS = {
    "chat": ("completion", "cannot chat (probably an embeddings model)"),
    "builder": ("tools", "calls no tools (the builder checks its drafts with one)"),
    "vision": ("vision", "cannot see images"),
    "embeddings": ("embedding", "makes no embeddings (probably a chat model)"),
}
_CAPABILITY_WORDS = {"completion": "chat", "tools": "tools", "vision": "vision", "embedding": "embeddings",
                     "thinking": "thinking"}


def capabilities(name: str, client: httpx.Client) -> set[str] | None:
    """What an installed model can do, as Ollama reports it ('completion',
    'embedding', 'vision', 'tools', …); None if unknown (not installed, a
    cloud model not pulled, an older Ollama)."""
    try:
        response = client.post(f"{settings.OLLAMA_URL}/api/show", json={"model": name})
        if response.status_code != 200:
            return None
        found = response.json().get("capabilities")
        return {str(c) for c in found} if isinstance(found, list) else None
    except (httpx.HTTPError, ValueError):
        return None


@dataclass(frozen=True)
class ModelSize:
    """A choice on the first start: the models measured for that much GPU
    memory (docs/reference/model_benchmarks.md, "In short")."""
    name: str
    memory: str
    chat: str
    builder: str
    embeddings: str
    note: str


SIZES = (
    ModelSize("Small", "up to 12 GB of GPU memory", "gemma4:e4b", "gemma4:e4b", "qwen3-embedding:0.6b",
              "build flows on a bigger computer or with a cloud model, run them here"),
    ModelSize("Standard", "12 to 24 GB", "gemma4:12b", "gemma4:12b", "qwen3-embedding:4b",
              "read the flows the builder writes before you trust them"),
    ModelSize("Large", "32 GB or more", "gemma4:26b", "qwen3.8:27b", "qwen3-embedding:4b",
              "two models of 17 to 19 GB in memory, each loaded when needed; about 40 GB to download"),
)
STANDARD = 2  # Enter on the size question


def models_chosen() -> bool:
    """Chosen once (in ~/VisualAgentForge/.env, ~/.env or the shell): then
    the first start does not ask again."""
    return any(os.environ.get(key) for key, _ in MODEL_SETTINGS.values())


def _pick(answer: str, installed: list[str], suggestion: str) -> str:
    """Enter: the suggestion; a number: that installed model; else the name typed."""
    text = answer.strip()
    if not text:
        return suggestion
    if text.isdigit() and 1 <= int(text) <= len(installed):
        return installed[int(text) - 1]
    return text


def choose_models(status: SetupStatus, ask: Callable[[str], str] = input,
                  out: Callable[[str], None] = print) -> dict[str, str]:
    """Asks for the chat, vision and embeddings model; returns the settings
    to save (VAF_DEFAULT_MODEL=…, …, and ALLOW_CLOUD_MODELS if a cloud model
    was chosen and allowed)."""
    installed = sorted(status.installed)
    client = httpx.Client(timeout=CHECK_TIMEOUT) if status.reachable else None
    known: dict[str, set[str] | None] = {}

    def caps(name: str) -> set[str] | None:
        if client is None:
            return None
        if name not in known:
            known[name] = capabilities(name, client)
        return known[name]

    def choose(role: str, suggestion: str) -> str:
        """Asks until the model can do the job, or the user wants it anyway."""
        need, problem = NEEDS[role]
        while True:
            name = _pick(ask(f"{MODEL_SETTINGS[role][1]} [{suggestion}]: "), installed, suggestion)
            found = caps(name)
            if found is None or need in found:
                return name
            again = ask(f"   {name} {problem}. Use it anyway? [y/N] ").strip().lower()
            if again in ("y", "yes", "j", "ja"):
                return name

    try:
        out("Which models should Visual Agent Forge use? Pick the size that fits your GPU memory (dedicated, "
            "or the share of shared memory the GPU may use); see docs/reference/model_benchmarks.md.")
        for number, size in enumerate(SIZES, 1):
            out(f"  {number}  {size.name:<9}{size.memory}: agents {size.chat}, builder {size.builder}")
            out(f"     {'':<9}{size.note}")
        out(f"  {len(SIZES) + 1}  Custom   each model yourself")
        while True:
            answer = ask(f"Choice [{STANDARD}]: ").strip() or str(STANDARD)
            if answer.isdigit() and 1 <= int(answer) <= len(SIZES) + 1:
                break
            out(f"   1 to {len(SIZES) + 1}, please.")
        if int(answer) <= len(SIZES):
            size = SIZES[int(answer) - 1]
            out(f"   {size.name}: agents and vision {size.chat}, builder {size.builder}, "
                f"knowledge base {size.embeddings}.")
            return _values(size.chat, size.builder, size.chat, size.embeddings, ask, out)

        out("Enter takes the suggestion in [ ].")
        if installed:
            out("Installed in Ollama:")
            for number, name in enumerate(installed, 1):
                found = caps(name)
                what = f"  ({', '.join(_CAPABILITY_WORDS[c] for c in sorted(found) if c in _CAPABILITY_WORDS)})" if found else ""
                out(f"  {number:>2}) {name}{what}")
            out("A number picks one of these; a name (also a cloud model, e.g. gemma4:31b-cloud) is pulled if needed.")
        elif not status.reachable:
            out("(Ollama does not answer, so the installed models cannot be listed; type names.)")

        chat = choose("chat", settings.DEFAULT_MODEL)
        builder_default = settings.BUILDER_MODEL
        if builder_default.strip().lower() == settings.DEFAULT_MODEL.strip().lower():
            builder_default = chat  # follows the chat model, as by default
        out("  (the builder writes flows: qwen3.8:27b wrote them right where smaller models did not)")
        builder = choose("builder", builder_default)
        vision_default = settings.DEFAULT_VISION_MODEL
        if vision_default.strip().lower() == settings.DEFAULT_MODEL.strip().lower():
            vision_default = chat  # one model for both, as by default
        vision = choose("vision", vision_default)
        out("  (for the knowledge base, qwen3-embedding:0.6b is much lighter than :4b, a little less precise)")
        embeddings = choose("embeddings", settings.DEFAULT_EMBEDDINGS_MODEL)
    finally:
        if client is not None:
            client.close()

    return _values(chat, builder, vision, embeddings, ask, out)


def _values(chat: str, builder: str, vision: str, embeddings: str, ask: Callable[[str], str],
            out: Callable[[str], None]) -> dict[str, str | None]:
    """The settings for the models chosen; one like the chat model is not
    saved (it follows the chat model, also when that changes later)."""
    chosen = {"chat": chat, "builder": builder, "vision": vision, "embeddings": embeddings}
    values: dict[str, str | None] = {MODEL_SETTINGS[role][0]: name for role, name in chosen.items()}
    for role in ("builder", "vision"):
        if chosen[role].strip() == chat.strip():
            values[MODEL_SETTINGS[role][0]] = None
    cloud = list(dict.fromkeys(name for name in (chat, builder, vision) if is_cloud_model(name)))
    if cloud and not os.environ.get(CLOUD_SETTING):
        answer = ask(f"{', '.join(cloud)} runs on ollama.com (prompts leave this computer; 'ollama signin' needed). "
                     f"Allow cloud models for all projects? [y/N] ").strip().lower()
        if answer in ("y", "yes", "j", "ja"):
            values[CLOUD_SETTING] = "true"
        else:
            out(f"   Not allowed: set {CLOUD_SETTING}=true in a project's .env to use it there.")
    note = measured_options.setup_note(chat)
    if note:
        out(f"   {note}")
    return values


def save_app_settings(values: dict[str, str | None]) -> None:
    """Writes the settings into ~/VisualAgentForge/.env (other lines stay;
    None removes a setting) and applies them to this process."""
    path = settings.VAF_DIR / ".env"
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    for key, value in values.items():
        pattern = re.compile(rf"^\s*#?\s*{re.escape(key)}\s*=")
        if value is None:
            lines = [text for text in lines if not re.match(rf"^\s*{re.escape(key)}\s*=", text)]
            os.environ.pop(key, None)
        else:
            index = next((i for i, text in enumerate(lines) if pattern.match(text)), None)
            if index is None:
                lines.append(f"{key}={value}")
            else:
                lines[index] = f"{key}={value}"
            os.environ[key] = value
        if key.startswith("VAF_"):
            setattr(settings, key.removeprefix("VAF_"), value or "")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def first_start(interactive: bool, ask: Callable[[str], str] = input,
                out: Callable[[str], None] = print, choose: bool | None = None) -> SetupStatus:
    """What the launcher does before starting VAF: report, and in a terminal
    offer to pull missing models (required ones first, then the optional
    vision model). Silent when the required models are there: a missing
    optional model is not worth a question on every start (`vaf setup
    --with-vision` pulls it). Never blocks the start without being asked.
    Before that, the first time (`choose`: None = not chosen yet), it asks
    which models to use."""
    status = check()
    if interactive and (choose if choose is not None else not models_chosen()):
        save_app_settings(choose_models(status, ask, out))
        out(f"Saved in {settings.VAF_DIR / '.env'} (change there, or run 'vaf setup --models').")
        out("")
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
