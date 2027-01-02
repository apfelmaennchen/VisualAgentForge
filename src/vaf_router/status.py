"""
VAF Router - What it serves, for a client's overview
====================================================
GET /vaf-router/status: the router's file, the Ollama behind it, the
local Gufo and the local FastFlowLM (their versions, what runs now) and
the servers with a url. VAF's dashboard shows it; a plain Ollama answers
this path with 404, so a client can tell the two apart.

The versions are asked once (podman's image label, `flm version`) and
kept: they change with an update, and an update restarts the router
anyway as a rule; asking podman at every dashboard refresh would not be
free.
"""

from __future__ import annotations

import re
import time
from typing import Any

from vaf_router.config import RouterConfig
from vaf_router.local_flm import LocalFlm
from vaf_router.local_gufo import LocalGufo, Runner, run_command

PATH = "/vaf-router/status"
_VERSION = re.compile(r"\d+\.\d+(?:\.\d+)*")


async def gufo_version(image: str, runner: Runner = run_command) -> str | None:
    """The version label of Gufo's image, None if podman does not have it (yet)."""
    code, output = await runner(["podman", "image", "inspect", "--format",
                                 '{{index .Config.Labels "org.opencontainers.image.version"}}', image])
    found = _VERSION.search(output) if code == 0 else None
    return found.group(0) if found else None


async def flm_version(command: str, runner: Runner = run_command) -> str | None:
    """FastFlowLM's version from `flm version` (else `--version`), None if neither says one."""
    for args in ([command, "version"], [command, "--version"]):
        code, output = await runner(args)
        found = _VERSION.search(output) if code == 0 else None
        if found:
            return found.group(0)
    return None


class Status:
    """The answer of the status path; the versions asked at the first call."""

    def __init__(self, config: RouterConfig, gufo: LocalGufo | None, flm: LocalFlm | None,
                 runner: Runner | None = None) -> None:
        self.config = config
        self.gufo = gufo
        self.flm = flm
        self.runner = runner
        self._versions: dict[str, str | None] | None = None

    async def versions(self) -> dict[str, str | None]:
        if self._versions is None:
            runner = self.runner or run_command
            self._versions = {
                "gufo": await gufo_version(self.config.gufo.image, runner) if self.config.local_routes else None,
                "flm": await flm_version(self.config.flm.command, runner) if self.config.flm_routes else None,
            }
        return self._versions

    async def build(self) -> dict[str, Any]:
        config = self.config
        versions = await self.versions()
        out: dict[str, Any] = {"listen": config.listen_url, "file": str(config.source), "ollama": config.ollama,
                               "gufo": None, "flm": None,
                               "servers": [{"name": r.name, "kind": r.kind, "url": r.url, "model": r.model}
                                           for r in config.routes.values() if not r.local and not r.local_flm]}
        if config.local_routes:
            gufo = self.gufo
            running = gufo.loaded if gufo else None
            idle = config.gufo.idle_stop
            out["gufo"] = {
                "version": versions["gufo"], "image": config.gufo.image, "url": config.gufo.url,
                "models": [r.name for r in config.local_routes], "running": running,
                "context": gufo.context if gufo and running else None,
                "stops_in": (max(0, int(idle - (time.monotonic() - gufo.last_used)))
                             if gufo and running and idle else None),
            }
        if config.flm_routes:
            flm = self.flm
            flm_running = bool(flm and flm.running)
            idle = config.flm.idle_stop
            out["flm"] = {
                "version": versions["flm"], "url": config.flm.url,
                "models": [r.name for r in config.flm_routes], "running": flm_running,
                "stops_in": (max(0, int(idle - (time.monotonic() - flm.last_used)))
                             if flm and flm_running and idle else None),
            }
        return out
