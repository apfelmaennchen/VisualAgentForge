"""Starts Visual Agent Forge (the `visual-agent-forge` command)."""

import sys
import subprocess
import urllib.request

from visual_agent_forge.config import settings


def check_ollama() -> bool:
    """True if the Ollama server (OLLAMA_HOST) answers."""
    try:
        with urllib.request.urlopen(settings.OLLAMA_URL + "/", timeout=2) as response:
            return response.status == 200
    except Exception:
        return False


def main():
    print("🚀 Starting Visual Agent Forge...")

    # A hint for the user; VAF also starts without Ollama
    if not check_ollama():
        print(f"⚠️  Ollama does not answer at {settings.OLLAMA_URL}.")
        print("   Please make sure Ollama is running ('ollama serve').\n")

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