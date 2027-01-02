"""
VAF Router - A local Gufo, started on demand
============================================
A `gufo` model without `url` in the router's file is one the router runs
itself in a podman container, so a local Gufo behaves nearly like Ollama:
the first request starts it, a request for another local Gufo model waits
for the running requests, stops it and starts the other, and after an
idle time it is stopped. Its context comes from the agents' num_ctx, as
with Ollama: it starts with the first request's, and a request asking
for more restarts it with that (a smaller one runs as it is, so agents
with different sizes on one model do not make it reload back and forth).
One at a time: Gufo is made for the Ryzen AI Max,
one GPU and its memory shared with the system; two heavyweights side by
side filled it (Gufo's Qwen4 with 28.8 GB, Ollama's qwen4 with 22 GB left
about 5 GB of 61). For the same reason Ollama's chat models are unloaded
before a start (its embedding models stay: the knowledge base needs them).

The container is the router's own (one name, replaced at each start);
containers started by hand (scripts/gufoctl) are left alone. It starts
with --no-download: a model not downloaded yet is refused at once, as
Ollama refuses one not pulled, instead of a request waiting minutes for a
download nobody sees; `vaf router --pull NAME` downloads it (pull()).

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import tempfile
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urlsplit

import httpx

from vaf_router.config import DEFAULT_LOCAL_CONTEXT, GufoSettings, Route

logger = logging.getLogger("vaf_router")

CONTAINER = "vaf-router-gufo"
_LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")

Runner = Callable[[list[str]], Awaitable[tuple[int, str]]]


class LocalGufoError(RuntimeError):
    """A local Gufo could not be started; the message says why (podman's or Gufo's own words)."""


async def run_command(args: list[str]) -> tuple[int, str]:
    """A command's exit code and its output (stdout and stderr together).
    The output goes to a file, not a pipe: `podman run -d` leaves conmon
    behind with its output, so a pipe never ends and reading it to the end
    waited forever (seen with Gufo ready and the router still waiting)."""
    with tempfile.TemporaryFile() as output:
        try:
            process = await asyncio.create_subprocess_exec(*args, stdin=asyncio.subprocess.DEVNULL,
                                                           stdout=output, stderr=output)
        except OSError as error:
            return 127, f"{args[0]}: {error.strerror or error}"
        code = await process.wait()
        output.seek(0)
        return code or 0, output.read().decode("utf-8", "replace")


PULL_CONTAINER = "vaf-router-gufo-pull"


def run_args(settings: GufoSettings, route: Route, context: int, pull: bool = False) -> list[str]:
    """podman run for one model: the devices of the machine, its models
    folder, Gufo's port on 127.0.0.1 only, the context asked for, no
    download. `pull`: in the foreground, a container of its own without a
    port (the router's may run beside it), downloading."""
    data = os.path.expanduser(settings.data)
    port = str(settings.port)
    name = PULL_CONTAINER if pull else CONTAINER
    args = ["podman", "run", *([] if pull else ["-d"]), "--replace", "--name", name,
            "--label", f"vaf-router.model={route.name}", "--userns=keep-id:uid=1000,gid=1000"]
    for device in settings.devices:
        args += ["--device", device]
    args += ["--group-add", "keep-groups", "--ulimit", "memlock=-1",
             *([] if pull else ["-p", f"127.0.0.1:{port}:{port}"]), "-v", f"{data}:/home/gufo/.local/share/gufo",
             settings.image, "gufo", "serve", "--host", "0.0.0.0", "--port", port, "llm",
             "--context", str(context), "--model", route.gufo_model, *([] if pull else ["--no-download"]),
             *route.gufo_options]
    return args


def pull(settings: GufoSettings, route: Route, out: Callable[[str], None] = print,
         popen: Callable[..., subprocess.Popen] = subprocess.Popen,
         stop: Callable[[list[str]], object] = subprocess.run) -> bool:
    """Downloads one model with Gufo's own progress, in the foreground, and
    stops Gufo once it starts loading it (the download done, before it
    takes memory). True if the model is there."""
    os.makedirs(os.path.expanduser(settings.data), exist_ok=True)
    args = run_args(settings, route, DEFAULT_LOCAL_CONTEXT, pull=True)
    process = popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                    text=True, bufsize=1)
    there = False
    try:
        for line in process.stdout or ():
            out(line.rstrip())
            if "event=load_started" in line:
                there = True
                break
    except KeyboardInterrupt:
        out("Stopped; a download broken off starts again next time.")
    finally:
        stop(["podman", "rm", "-f", "-t", "5", PULL_CONTAINER])
        if process.stdout:
            process.stdout.close()
        process.wait()
    out(f"✔ {route.name}: {route.gufo_model} downloaded" if there else f"✘ {route.name}: {route.gufo_model} not downloaded")
    return there


class _Holder(Protocol):
    async def _release(self) -> None: ...


def _hint(output: str) -> str:
    """What to do about a refusal that is not podman's or Gufo's own: an
    old terminal session's D-Bus address (see the router docs)."""
    if "sd-bus call" in output:
        return (" — systemd refused podman over D-Bus: you may have to restart your terminal session "
                "(an old tmux or screen session keeps an outdated DBUS_SESSION_BUS_ADDRESS; start VAF in a "
                "new one, see docs/reference/router.md)")
    return ""


@dataclass
class Lease:
    """One request's hold on the loaded model (a local Gufo's or the local
    FastFlowLM's); released once, however the request ends (answered,
    failed, the client gone)."""
    owner: _Holder
    load: float  # seconds this request waited for a start (0: it was loaded)
    _released: bool = field(default=False, repr=False)

    async def release(self) -> None:
        if not self._released:
            self._released = True
            await self.owner._release()


class LocalGufo:
    """The router's one local Gufo container and which model it holds."""

    def __init__(self, settings: GufoSettings, ollama: str, client: httpx.AsyncClient,
                 runner: Runner = run_command, poll: float = 1.0) -> None:
        self.settings = settings
        self.ollama = ollama
        self.client = client
        self.runner = runner
        self.poll = poll
        self.loaded: str | None = None
        self.context = 0  # the loaded one's context
        self.last_used = time.monotonic()
        self._active = 0
        self._switch = asyncio.Lock()
        self._idle = asyncio.Condition()

    @staticmethod
    def needed(route: Route, num_ctx: int | None) -> int:
        """The context a request needs: its num_ctx, else the limit of the
        file (if smaller), else DEFAULT_LOCAL_CONTEXT."""
        if num_ctx:
            return num_ctx
        return min(route.context, DEFAULT_LOCAL_CONTEXT) if route.context else DEFAULT_LOCAL_CONTEXT

    async def acquire(self, route: Route, num_ctx: int | None = None) -> Lease:
        """The model loaded for one request: started if it is not, or with
        a larger context if it needs one, after the running requests ended."""
        needed = self.needed(route, num_ctx)
        async with self._switch:
            if self.loaded == route.name and self.context >= needed and await self._ready():
                await self._hold()
                return Lease(self, 0.0)
            context = max(needed, self.context) if self.loaded == route.name else needed
            started = time.perf_counter()  # monotonic ticks in 15 ms on Windows: a short start read as 0
            async with self._idle:
                await self._idle.wait_for(lambda: self._active == 0)
            await self._stop()
            await self._unload_ollama()
            await self._start(route, context)
            await self._hold()
            return Lease(self, time.perf_counter() - started)

    async def unload(self) -> None:
        """Stopped once its requests ended (a client's keep_alive 0)."""
        async with self._switch:
            async with self._idle:
                await self._idle.wait_for(lambda: self._active == 0)
            await self._stop()

    async def stop_if_idle(self) -> bool:
        """Stopped if nothing asked for it for idle_stop seconds."""
        idle = self.settings.idle_stop
        if not idle or self.loaded is None or self._active or time.monotonic() - self.last_used < idle:
            return False
        async with self._switch:
            if self.loaded is None or self._active or time.monotonic() - self.last_used < idle:
                return False
            logger.info("Local Gufo %s idle for %.0f s: stopping it", self.loaded, idle)
            await self._stop()
            return True

    async def watch(self) -> None:
        """The idle check, until cancelled (the router's lifespan)."""
        step = min(30.0, self.settings.idle_stop / 4) if self.settings.idle_stop else 30.0
        while True:
            await asyncio.sleep(step)
            try:
                await self.stop_if_idle()
            except Exception:  # noqa: BLE001 - the check must go on; the next request says what is wrong
                logger.exception("Idle check of the local Gufo failed")

    async def shutdown(self) -> None:
        """Stopped with the router: nobody else would free its memory."""
        if self.loaded is not None:
            await self._stop()

    async def _hold(self) -> None:
        async with self._idle:
            self._active += 1
            self.last_used = time.monotonic()

    async def _release(self) -> None:
        async with self._idle:
            self._active -= 1
            self.last_used = time.monotonic()
            self._idle.notify_all()

    async def _ready(self) -> bool:
        try:
            answer = await self.client.get(f"{self.settings.url}/ready", timeout=5.0)
        except httpx.HTTPError:
            return False
        return answer.status_code == 200

    async def _stop(self) -> None:
        if self.loaded:
            logger.info("Stopping local Gufo %s", self.loaded)
        await self.runner(["podman", "rm", "-f", "-t", "10", CONTAINER])
        self.loaded = None
        self.context = 0

    async def _start(self, route: Route, context: int) -> None:
        os.makedirs(os.path.expanduser(self.settings.data), exist_ok=True)
        logger.info("Starting local Gufo %s (%s, context %d)", route.name, route.gufo_model, context)
        code, output = await self.runner(run_args(self.settings, route, context))
        if code != 0:
            raise LocalGufoError(f"podman run failed: {output.strip()[-500:]}{_hint(output)}")
        deadline = time.monotonic() + self.settings.ready_timeout
        while time.monotonic() < deadline:
            if await self._ready():
                self.loaded, self.context = route.name, context
                logger.info("Local Gufo %s ready", route.name)
                return
            code, running = await self.runner(["podman", "inspect", "-f", "{{.State.Running}}", CONTAINER])
            if code != 0 or running.strip() != "true":
                _, log = await self.runner(["podman", "logs", "--tail", "15", CONTAINER])
                await self.runner(["podman", "rm", "-f", CONTAINER])
                if "not installed" in log:
                    raise LocalGufoError(f"{route.gufo_model} is not downloaded yet; download it with "
                                         f"'vaf router --pull {route.name}'. Gufo: {log.strip()[-500:]}")
                raise LocalGufoError(f"Gufo stopped while loading {route.gufo_model}: {log.strip()[-1500:]}")
            await asyncio.sleep(self.poll)
        _, log = await self.runner(["podman", "logs", "--tail", "15", CONTAINER])
        await self.runner(["podman", "rm", "-f", "-t", "10", CONTAINER])
        raise LocalGufoError(f"not ready after {self.settings.ready_timeout:.0f} s (ready_timeout in [gufo]), "
                             f"stopped; the end of its log: {log.strip()[-1500:]}")

    async def _unload_ollama(self) -> None:
        """Ollama's chat models out of memory (keep_alive 0), its embedding
        models left; only an Ollama on this machine shares the memory."""
        if urlsplit(self.ollama).hostname not in _LOCAL_HOSTS:
            return
        try:
            answer = await self.client.get(f"{self.ollama}/api/ps", timeout=10.0)
            loaded = [str(m.get("name")) for m in (answer.json() or {}).get("models") or []]
        except (httpx.HTTPError, ValueError) as error:
            logger.warning("Ollama (%s) not asked which models are loaded: %s", self.ollama, error)
            return
        for name in loaded:
            try:
                show = await self.client.post(f"{self.ollama}/api/show", json={"model": name}, timeout=10.0)
                if "embedding" in ((show.json() or {}).get("capabilities") or []):
                    continue
                logger.info("Unloading Ollama's %s for the local Gufo", name)
                await self.client.post(f"{self.ollama}/api/generate", json={"model": name, "keep_alive": 0},
                                       timeout=60.0)
            except (httpx.HTTPError, ValueError) as error:
                logger.warning("Ollama's %s not unloaded: %s", name, error)
