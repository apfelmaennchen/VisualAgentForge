"""
Visual Agent Forge - `vaf router`
=================================
Runs the VAF Router (src/vaf_router) in the foreground, or checks the
servers of its file. The router is its own program; VAF only passes the
file: VAF_ROUTER_CONFIG, else ~/VisualAgentForge/router.toml.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

from visual_agent_forge.config import settings


def router_file(given: str | None = None) -> Path:
    return Path(given or settings.ROUTER_CONFIG or settings.DIR / "router.toml").expanduser()


def router_command(file: Path, check: bool = False, pull: str | None = None) -> list[str]:
    """The router as a process of its own (Ctrl-C ends it cleanly; the
    launcher starts the same)."""
    return [sys.executable, "-m", "vaf_router", str(file), *(["--check"] if check else []),
            *(["--pull", pull] if pull else [])]


async def cmd_router(args) -> int:
    try:
        return subprocess.run(router_command(router_file(args.file), args.check,
                                             getattr(args, "pull", None))).returncode
    except KeyboardInterrupt:
        return 0


def add_parsers(sub: Any) -> None:
    router = sub.add_parser("router", help="run the VAF Router (Ollama's API in front of OpenAI servers and "
                                           "other Ollamas), or check its servers")
    router.add_argument("file", nargs="?", help="the router's file (default VAF_ROUTER_CONFIG, else "
                                                "~/VisualAgentForge/router.toml)")
    router.add_argument("--check", action="store_true", help="ask each server whether it answers, then end")
    router.add_argument("--pull", metavar="NAME", help="download a local Gufo model of the file "
                                                       "(with Gufo's progress), then end")
    router.set_defaults(func=cmd_router)
