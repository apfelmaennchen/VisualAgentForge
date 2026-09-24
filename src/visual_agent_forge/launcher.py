"""Starts Visual Agent Forge (the `visual-agent-forge` command): checks
Ollama and the models, then runs the app with uvicorn."""

import subprocess
import sys
from urllib.parse import urlsplit

from visual_agent_forge import setup_check
from visual_agent_forge.config import PACKAGE_DIR, settings

DEFAULT_PORT = 8000


def api_port() -> int:
    """The port of VAF_API_URL: the UI calls the API there, so the server
    must listen on it."""
    try:
        return urlsplit(settings.API_URL).port or DEFAULT_PORT
    except ValueError:
        return DEFAULT_PORT


def uvicorn_command() -> list[str]:
    # uvicorn from the same Python environment (e.g. the uv tool install).
    # '::' listens on IPv6 (and IPv4 where the system maps it): keep it.
    cmd = [
        sys.executable, "-m", "uvicorn", "visual_agent_forge.frontend.main:app",
        "--host", "::", "--port", str(api_port()),
    ]
    if not settings.ACCESS_LOG:
        # No line per HTTP request: the UI polls every few seconds. VAF logs
        # its own events (jobs, tools, flows, indexing) to the 'vaf' logger.
        cmd.append("--no-access-log")
    if settings.ENV == "development":
        # Only VAF's own code: uvicorn watches the working directory by
        # default, and started from the home folder a script saved in a
        # project restarted the server mid-session.
        cmd += ["--reload", "--reload-dir", str(PACKAGE_DIR)]
    return cmd


def main() -> None:
    print("🚀 Starting Visual Agent Forge...")

    # Ollama and the configured models; in a terminal missing models can be
    # pulled right away. VAF also starts without them (the UI shows a banner).
    try:
        setup_check.first_start(interactive=sys.stdin.isatty())
    except KeyboardInterrupt:
        print("\n   Skipped; pull later with 'vaf setup' or in the UI.")
    print()

    try:
        result = subprocess.run(uvicorn_command())
    except KeyboardInterrupt:
        print("\n👋 Visual Agent Forge stopped.")
        sys.exit(0)
    if result.returncode != 0:
        # uvicorn has printed why (e.g. the port is in use); no traceback on top
        print(f"\nVisual Agent Forge stopped (exit code {result.returncode}).", file=sys.stderr)
        sys.exit(result.returncode)


if __name__ == "__main__":
    main()
