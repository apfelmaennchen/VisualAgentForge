"""
VAF Router - Its configuration
==============================
One TOML file says where the router listens, where Ollama is and which
model names go to another server. A model not listed goes to Ollama
unchanged, so the file lists only what lives elsewhere. Every mistake in
the file stops the start with a message naming the key: a router that
guessed would send an agent's calls to the wrong machine, unseen.

A `gufo` model without `url` is a local Gufo the router starts itself
(see local_gufo.py); [gufo] holds what all of them share. An `flm` model
without `url` is served by a local `flm serve` the router starts
(local_flm.py); [flm] holds its settings.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

# ollama: another Ollama, passed through; openai: any server of the OpenAI
# API; llama-server and gufo: the same API plus /props (the context size);
# flm: FastFlowLM, the same API plus /v1/models/{id} (context, capabilities)
# and its own names for some fields and times
KINDS = ("ollama", "openai", "llama-server", "gufo", "flm")
OPENAI_KINDS = ("openai", "llama-server", "gufo", "flm")

DEFAULT_LISTEN = "127.0.0.1:11435"
DEFAULT_OLLAMA = "http://localhost:11434"
DEFAULT_CAPABILITIES = ("completion", "tools")
CAPABILITIES = ("completion", "tools", "thinking", "vision", "embedding", "insert")

_TOP_KEYS = {"listen", "ollama", "models", "gufo", "flm"}
_FLM_KEYS = {"command", "port", "idle_stop", "ready_timeout", "options"}
DEFAULT_FLM_PORT = 52625  # FastFlowLM's own default
_MODEL_KEYS = {"url", "kind", "model", "api_key_env", "context", "family", "capabilities", "timeout",
               "gufo_model", "gufo_options"}
_GUFO_KEYS = {"image", "data", "port", "idle_stop", "ready_timeout", "devices"}

DEFAULT_GUFO_IMAGE = "ghcr.io/gufo-org/toolboxes/gufo-runtime:latest"
DEFAULT_GUFO_PORT = 8090
# A local Gufo's context when a request names none (an agent with num_ctx
# default); never the model's own: Qwen4's 1M tokens took 31 GB of cache
DEFAULT_LOCAL_CONTEXT = 32768
# The Ryzen AI Max's GPU and NPU, the machine Gufo is made for
DEFAULT_GUFO_DEVICES = ("/dev/kfd", "/dev/dri", "/dev/accel/accel0")


class ConfigError(ValueError):
    """The router's file is wrong; the message names the file and the key."""


@dataclass(frozen=True)
class Route:
    """Where one model name goes."""
    name: str
    url: str
    kind: str
    model: str = ""  # its name on that server; empty: gufo and llama-server serve one model, ollama the same name
    api_key_env: str = ""  # the environment variable holding a key, sent as 'Authorization: Bearer'
    context: int = 0  # the server's context size; 0: read from /props. A local Gufo: the largest num_ctx it is started with (0: no limit)
    family: str = ""  # what /api/show reports as family (VAF decides by it, e.g. gemma4)
    capabilities: tuple[str, ...] = DEFAULT_CAPABILITIES
    timeout: float = 0.0  # seconds without a byte from the server; 0: wait as long as it takes
    gufo_model: str = ""  # set: a local Gufo the router starts with this model (url: its own port)
    gufo_options: tuple[str, ...] = ()  # more options for `gufo serve llm`, e.g. --stream-experts
    local_flm: bool = False  # an flm model without url: served by the router's own `flm serve`

    @property
    def translated(self) -> bool:
        return self.kind in OPENAI_KINDS

    @property
    def local(self) -> bool:
        return bool(self.gufo_model)

    def headers(self) -> dict[str, str]:
        """The key from the environment, read per request (a key set after
        the start counts), never logged or put into an error."""
        if not self.api_key_env:
            return {}
        key = os.environ.get(self.api_key_env, "")
        if not key:
            raise ConfigError(f"Model '{self.name}': the environment variable {self.api_key_env} "
                              "(api_key_env) is not set.")
        return {"Authorization": f"Bearer {key}"}

    def upstream_model(self) -> str:
        return self.model or (self.name if self.kind == "ollama" else "")


@dataclass(frozen=True)
class GufoSettings:
    """How the router runs a local Gufo: one container at a time."""
    image: str = DEFAULT_GUFO_IMAGE
    data: str = "~/.local/share/gufo"  # its models; downloaded on a model's first start
    port: int = DEFAULT_GUFO_PORT
    idle_stop: float = 900.0  # seconds without a request until it is stopped; 0: never
    ready_timeout: float = 600.0  # seconds a start may take (no download: vaf router --pull does that)
    devices: tuple[str, ...] = DEFAULT_GUFO_DEVICES

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"


@dataclass(frozen=True)
class FlmSettings:
    """How the router runs a local FastFlowLM: one `flm serve` for all its
    models (it loads and switches them itself)."""
    command: str = "flm"
    port: int = DEFAULT_FLM_PORT
    idle_stop: float = 900.0  # seconds without a request until it is stopped; 0: never
    ready_timeout: float = 120.0
    options: tuple[str, ...] = ()  # more options for `flm serve`, e.g. --max-loaded-models 2

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"


@dataclass(frozen=True)
class RouterConfig:
    host: str = "127.0.0.1"
    port: int = 11435
    ollama: str = DEFAULT_OLLAMA
    routes: dict[str, Route] = field(default_factory=dict)
    source: str = ""
    gufo: GufoSettings = field(default_factory=GufoSettings)
    flm: FlmSettings = field(default_factory=FlmSettings)

    @property
    def local_routes(self) -> list[Route]:
        return [r for r in self.routes.values() if r.local]

    @property
    def flm_routes(self) -> list[Route]:
        return [r for r in self.routes.values() if r.local_flm]

    def route(self, model: str) -> Route | None:
        """The route of a model name as clients send it ('name' or
        'name:latest'); None: it goes to Ollama as it is."""
        name = (model or "").strip()
        found = self.routes.get(name)
        if found is None and name.endswith(":latest"):
            found = self.routes.get(name[: -len(":latest")])
        return found

    @property
    def listen_url(self) -> str:
        host = f"[{self.host}]" if ":" in self.host else self.host
        return f"http://{host}:{self.port}"


def _url(value: object, where: str) -> str:
    text = str(value or "").strip().rstrip("/")
    parts = urlsplit(text)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ConfigError(f"{where}: '{value}' is no http(s) URL, e.g. 'http://gpu-box:8081'.")
    return text


def _listen(value: object, where: str) -> tuple[str, int]:
    text = str(value).strip()
    host, _, port = text.rpartition(":")
    host = host.strip("[]")
    if not host or not port.isdigit() or not 0 < int(port) < 65536:
        raise ConfigError(f"{where}: '{value}' is no host:port, e.g. '{DEFAULT_LISTEN}'.")
    return host, int(port)


def _gufo(raw: object, where: str) -> GufoSettings:
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: [gufo] must be a table.")
    unknown = sorted(set(raw) - _GUFO_KEYS)
    if unknown:
        raise ConfigError(f"{where}: [gufo] has unknown keys {unknown}; valid: {', '.join(sorted(_GUFO_KEYS))}.")
    port = raw.get("port", DEFAULT_GUFO_PORT)
    if not isinstance(port, int) or not 0 < port < 65536:
        raise ConfigError(f"{where}: [gufo] port must be a port number.")
    for key in ("idle_stop", "ready_timeout"):
        if not isinstance(raw.get(key, 0), (int, float)) or raw.get(key, 0) < 0:
            raise ConfigError(f"{where}: [gufo] {key} must be seconds.")
    devices = raw.get("devices", list(DEFAULT_GUFO_DEVICES))
    if not isinstance(devices, list) or not all(isinstance(d, str) for d in devices):
        raise ConfigError(f"{where}: [gufo] devices must be a list of paths.")
    defaults = GufoSettings()
    return GufoSettings(image=str(raw.get("image") or defaults.image), data=str(raw.get("data") or defaults.data),
                        port=port, idle_stop=float(raw.get("idle_stop", defaults.idle_stop)),
                        ready_timeout=float(raw.get("ready_timeout", defaults.ready_timeout)),
                        devices=tuple(devices))


def _flm(raw: object, where: str) -> FlmSettings:
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: [flm] must be a table.")
    unknown = sorted(set(raw) - _FLM_KEYS)
    if unknown:
        raise ConfigError(f"{where}: [flm] has unknown keys {unknown}; valid: {', '.join(sorted(_FLM_KEYS))}.")
    port = raw.get("port", DEFAULT_FLM_PORT)
    if not isinstance(port, int) or not 0 < port < 65536:
        raise ConfigError(f"{where}: [flm] port must be a port number.")
    for key in ("idle_stop", "ready_timeout"):
        if not isinstance(raw.get(key, 0), (int, float)) or raw.get(key, 0) < 0:
            raise ConfigError(f"{where}: [flm] {key} must be seconds.")
    options = raw.get("options", [])
    if not isinstance(options, list) or not all(isinstance(o, str) for o in options) or "--port" in options:
        raise ConfigError(f"{where}: [flm] options must be a list of strings, without --port (port sets it).")
    defaults = FlmSettings()
    return FlmSettings(command=str(raw.get("command") or defaults.command), port=port,
                       idle_stop=float(raw.get("idle_stop", defaults.idle_stop)),
                       ready_timeout=float(raw.get("ready_timeout", defaults.ready_timeout)),
                       options=tuple(options))


def _route(name: str, raw: object, where: str, gufo: GufoSettings, flm: FlmSettings) -> Route:
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: [models.{name}] must be a table with url and kind.")
    unknown = sorted(set(raw) - _MODEL_KEYS)
    nested = [k for k in unknown if isinstance(raw[k], dict)]
    if nested:
        # TOML reads [models.qwen3.8-gufo] as the table qwen3 holding 8-gufo
        raise ConfigError(f"{where}: [models.{name}.{nested[0]}]: a model name with a dot needs quotes, "
                          f'[models."{name}.{nested[0]}"].')
    if unknown:
        raise ConfigError(f"{where}: [models.{name}] has unknown keys {unknown}; "
                          f"valid: {', '.join(sorted(_MODEL_KEYS))}.")
    kind = str(raw.get("kind") or "")
    if kind not in KINDS:
        raise ConfigError(f"{where}: [models.{name}] kind '{kind}' is unknown; one of {', '.join(KINDS)}.")
    local = "gufo_model" in raw
    if local and (kind != "gufo" or "url" in raw):
        raise ConfigError(f"{where}: [models.{name}] gufo_model is for a local Gufo: kind gufo, without url "
                          "(the router starts it on its own port).")
    if "gufo_options" in raw and not local:
        raise ConfigError(f"{where}: [models.{name}] gufo_options needs gufo_model.")
    local_flm = kind == "flm" and "url" not in raw
    if "url" not in raw and not local and not local_flm:
        raise ConfigError(f"{where}: [models.{name}] needs url (or, for a local Gufo, gufo_model).")
    options = raw.get("gufo_options", [])
    if not isinstance(options, list) or not all(isinstance(o, str) for o in options) or any(
            o.startswith(("--context", "--model", "--port", "--host", "--no-download")) for o in options):
        raise ConfigError(f"{where}: [models.{name}] gufo_options must be a list of strings, "
                          "without --context, --model, --port, --host and --no-download (the router sets them).")
    context = raw.get("context", 0)
    if not isinstance(context, int) or context < 0:
        raise ConfigError(f"{where}: [models.{name}] context must be a whole number of tokens.")
    timeout = raw.get("timeout", 0)
    if not isinstance(timeout, (int, float)) or timeout < 0:
        raise ConfigError(f"{where}: [models.{name}] timeout must be seconds (0: no limit).")
    if kind == "openai":
        # No /props on such a server: without these the router could neither
        # name the model nor check an agent's num_ctx
        missing = [k for k in ("model", "context") if not raw.get(k)]
        if missing:
            raise ConfigError(f"{where}: [models.{name}] (kind openai) needs {' and '.join(missing)}.")
    if kind == "flm" and not raw.get("model"):
        # One FastFlowLM server holds several models: the name picks one
        raise ConfigError(f"{where}: [models.{name}] (kind flm) needs model, e.g. 'gemma4-mtp:e4b'.")
    # FastFlowLM reports them itself (/v1/models/{id}): empty means ask it
    capabilities = raw.get("capabilities", [] if kind == "flm" else list(DEFAULT_CAPABILITIES))
    if not isinstance(capabilities, list) or any(c not in CAPABILITIES for c in capabilities):
        raise ConfigError(f"{where}: [models.{name}] capabilities must be a list of {', '.join(CAPABILITIES)}.")
    return Route(
        name=name,
        url=gufo.url if local else flm.url if local_flm else _url(raw["url"], f"{where}: [models.{name}] url"),
        kind=kind,
        model=str(raw.get("model") or ""),
        api_key_env=str(raw.get("api_key_env") or ""),
        context=context,
        family=str(raw.get("family") or ""),
        capabilities=tuple(str(c) for c in capabilities),
        timeout=float(timeout),
        gufo_model=str(raw.get("gufo_model") or ""),
        gufo_options=tuple(options),
        local_flm=local_flm,
    )


def parse(text: str, source: str = "router.toml") -> RouterConfig:
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{source}: not valid TOML ({error}).") from error
    unknown = sorted(set(raw) - _TOP_KEYS)
    if unknown:
        raise ConfigError(f"{source}: unknown keys {unknown}; valid: listen, ollama, [gufo], [flm], [models.<name>].")
    host, port = _listen(raw.get("listen", DEFAULT_LISTEN), f"{source}: listen")
    ollama = _url(raw.get("ollama", DEFAULT_OLLAMA), f"{source}: ollama")
    models = raw.get("models") or {}
    if not isinstance(models, dict):
        raise ConfigError(f"{source}: models must be tables, [models.<name>].")
    gufo = _gufo(raw.get("gufo", {}), source)
    flm = _flm(raw.get("flm", {}), source)
    config = RouterConfig(host=host, port=port, ollama=ollama,
                          routes={name: _route(name, value, source, gufo, flm) for name, value in models.items()},
                          source=source, gufo=gufo, flm=flm)
    own = urlsplit(config.listen_url)
    for url in [ollama, *(r.url for r in config.routes.values())]:
        target = urlsplit(url)
        # OLLAMA_HOST pointing at the router is how clients use it: the router
        # itself must not follow it back to itself
        if target.port == own.port and target.hostname in (host, "localhost", "127.0.0.1", "::1"):
            raise ConfigError(f"{source}: {url} is the router's own address (listen = '{host}:{port}'); "
                              "name the server behind it.")
    return config


def load(path: Path) -> RouterConfig:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise ConfigError(f"Cannot read the router's file {path}: {error.strerror or error}.") from error
    return parse(text, str(path))
