"""
VAF Router - A local FastFlowLM, started on demand
==================================================
An `flm` model without `url` in the router's file is served by one
`flm serve` the router starts itself, without a model: FastFlowLM loads
and switches the models a request names on its own (the NPU's, and with
--max-loaded-models 2 an NPU and a GPU model side by side), so unlike the
local Gufo there is nothing to switch here, only a process to start at
the first request, to stop after an idle time, when the router ends and
when a client unloads (keep_alive 0: `vaf bench` measures a cold start
that way). It runs natively (no container): FastFlowLM is installed on
the machine. A model not installed is refused before the request, with
`flm pull`, instead of FastFlowLM downloading it while a request waits.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import subprocess
import tempfile
import time
from collections.abc import Awaitable, Callable
from typing import IO, Any

import httpx

from vaf_router.config import FlmSettings, Route
from vaf_router.local_gufo import Lease

logger = logging.getLogger("vaf_router")


class LocalFlmError(RuntimeError):
    """The local FastFlowLM could not serve a model; the message says why."""


class Process:
    """`flm serve` as a child of the router, its output in a file (a pipe
    nobody reads would fill and stop it)."""

    def __init__(self, process: asyncio.subprocess.Process, log: IO[bytes]) -> None:
        self.process = process
        self.log = log

    @property
    def running(self) -> bool:
        return self.process.returncode is None

    def tail(self, chars: int = 1500) -> str:
        self.log.flush()
        self.log.seek(0)
        return self.log.read().decode("utf-8", "replace").strip()[-chars:]

    async def stop(self) -> None:
        if self.running:
            self.process.terminate()
            try:
                await asyncio.wait_for(self.process.wait(), 10)
            except TimeoutError:
                self.process.kill()
                await self.process.wait()
        self.log.close()


async def start_process(args: list[str]) -> Process:
    log = tempfile.TemporaryFile()
    try:
        process = await asyncio.create_subprocess_exec(*args, stdin=asyncio.subprocess.DEVNULL,
                                                       stdout=log, stderr=log)
    except OSError as error:
        log.close()
        raise LocalFlmError(f"{args[0]} could not be started: {error.strerror or error} "
                            "(is FastFlowLM installed? [flm] command names it)") from error
    return Process(process, log)


Starter = Callable[[list[str]], Awaitable[Any]]


def serve_args(settings: FlmSettings) -> list[str]:
    return [settings.command, "serve", "--port", str(settings.port), *settings.options]


def pull(settings: FlmSettings, route: Route, out: Callable[[str], None] = print,
         run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> bool:
    """`flm pull` with FastFlowLM's own progress, in the foreground."""
    model = route.upstream_model()
    try:
        done = run([settings.command, "pull", model])
    except OSError as error:
        out(f"✘ {settings.command}: {error.strerror or error}")
        return False
    there = done.returncode == 0
    out(f"✔ {route.name}: {model} downloaded" if there else f"✘ {route.name}: {model} not downloaded")
    return there


class LocalFlm:
    """The router's one `flm serve` and the requests running on it."""

    def __init__(self, settings: FlmSettings, client: httpx.AsyncClient, starter: Starter = start_process,
                 poll: float = 0.5) -> None:
        self.settings = settings
        self.client = client
        self.starter = starter
        self.poll = poll
        self.process: Any = None
        self.installed: set[str] = set()  # models FastFlowLM said are installed
        self.last_used = time.monotonic()
        self._active = 0
        self._switch = asyncio.Lock()
        self._idle = asyncio.Condition()

    @property
    def running(self) -> bool:
        return self.process is not None and self.process.running

    async def acquire(self, route: Route) -> Lease:
        """FastFlowLM running and the model installed, for one request;
        the lease's load is the seconds `flm serve` took to start."""
        async with self._switch:
            started = time.perf_counter()  # monotonic ticks in 15 ms on Windows: a short start read as 0
            load = 0.0
            if not self.running or not await self._ready():
                await self._stop()
                await self._start()
                load = time.perf_counter() - started
            await self._check_installed(route)
            await self._hold()
            return Lease(self, load)

    async def unload(self) -> None:
        """Stopped once its requests ended (a client's keep_alive 0): the
        next request starts it, and FastFlowLM loads the model again."""
        async with self._switch:
            async with self._idle:
                await self._idle.wait_for(lambda: self._active == 0)
            await self._stop()

    async def stop_if_idle(self) -> bool:
        idle = self.settings.idle_stop
        if not idle or not self.running or self._active or time.monotonic() - self.last_used < idle:
            return False
        async with self._switch:
            if not self.running or self._active or time.monotonic() - self.last_used < idle:
                return False
            logger.info("Local FastFlowLM idle for %.0f s: stopping it", idle)
            await self._stop()
            return True

    async def watch(self) -> None:
        step = min(30.0, self.settings.idle_stop / 4) if self.settings.idle_stop else 30.0
        while True:
            await asyncio.sleep(step)
            try:
                await self.stop_if_idle()
            except Exception:  # noqa: BLE001 - the check must go on; the next request says what is wrong
                logger.exception("Idle check of the local FastFlowLM failed")

    async def shutdown(self) -> None:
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
            answer = await self.client.get(f"{self.settings.url}/health", timeout=5.0)
        except httpx.HTTPError:
            return False
        return answer.status_code == 200

    async def _stop(self) -> None:
        if self.process is not None:
            if self.process.running:
                logger.info("Stopping local FastFlowLM")
            with contextlib.suppress(ProcessLookupError):
                await self.process.stop()
        self.process = None
        self.installed.clear()

    async def _start(self) -> None:
        args = serve_args(self.settings)
        logger.info("Starting local FastFlowLM: %s", " ".join(args))
        self.process = await self.starter(args)
        deadline = time.monotonic() + self.settings.ready_timeout
        while time.monotonic() < deadline:
            if await self._ready():
                logger.info("Local FastFlowLM ready on port %d", self.settings.port)
                return
            if not self.process.running:
                log = self.process.tail()
                await self._stop()
                raise LocalFlmError(f"flm serve ended at its start: {log}")
            await asyncio.sleep(self.poll)
        log = self.process.tail()
        await self._stop()
        raise LocalFlmError(f"not ready after {self.settings.ready_timeout:.0f} s (ready_timeout in [flm]), "
                            f"stopped; the end of its output: {log}")

    async def _check_installed(self, route: Route) -> None:
        model = route.upstream_model()
        if model in self.installed:
            return
        try:
            answer = await self.client.get(f"{self.settings.url}/v1/models/{model}", timeout=10.0)
        except httpx.HTTPError as error:
            raise LocalFlmError(f"FastFlowLM not asked about {model}: {error}") from error
        if answer.status_code == 404:
            raise LocalFlmError(f"FastFlowLM does not know {model} (flm list shows its models).")
        if answer.status_code == 200 and not (answer.json() or {}).get("installed"):
            raise LocalFlmError(f"{model} is not downloaded yet; download it with "
                                f"'vaf router --pull {route.name}' (or flm pull {model}).")
        self.installed.add(model)
