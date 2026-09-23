"""Starts Visual Agent Forge (the `visual-agent-forge` command)."""

import sys
import subprocess

from visual_agent_forge import setup_check
from visual_agent_forge.config import settings


def main():
    print("🚀 Starting Visual Agent Forge...")

    # Ollama and the configured models; in a terminal missing models can be
    # pulled right away. VAF also starts without them (the UI shows a banner).
    try:
        setup_check.first_start(interactive=sys.stdin.isatty())
    except KeyboardInterrupt:
        print("\n   Skipped; pull later with 'vaf setup' or in the UI.")
    print()

    # uvicorn from the same Python environment (e.g. the uv tool install)
    cmd = [
        sys.executable,
        "-m", "uvicorn",
        "visual_agent_forge.frontend.main:app",
        "--host", "::",
        "--port", "8000",
    ]

    # VAF_ENV=development: reload on code changes
    if settings.ENV == "development":
        cmd.append("--reload")

    try:
        subprocess.run(cmd, check=True)
    except KeyboardInterrupt:
        print("\n👋 Visual Agent Forge stopped.")
        sys.exit(0)

if __name__ == "__main__":
    main()