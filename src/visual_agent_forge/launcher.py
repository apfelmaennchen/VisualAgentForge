"""Starts Visual Agent Forge (the `visual-agent-forge` command): checks
Ollama and the models, then runs the server (server.py), by default on
localhost only (VAF_HOST)."""

import socket
import subprocess
import sys
import time
from urllib.parse import urlsplit

from visual_agent_forge import server, setup_check
from visual_agent_forge.config import settings, write_env_example

DEFAULT_PORT = 8000


def api_port() -> int:
    """The port of VAF_API_URL: the UI calls the API there, so the server
    must listen on it."""
    try:
        return urlsplit(settings.API_URL).port or DEFAULT_PORT
    except ValueError:
        return DEFAULT_PORT


def server_command() -> list[str]:
    """The server as a process of its own, from the same Python environment
    (e.g. the uv tool install); see server.py."""
    return [sys.executable, "-m", "visual_agent_forge.server", str(api_port())]


def exposure_warning() -> str | None:
    """A warning when VAF listens beyond this computer: the UI has no login."""
    addresses = server.listen_addresses(settings.HOST)
    if server.is_local_only(addresses):
        return None
    return (
        f"⚠️  VAF_HOST={settings.HOST}: Visual Agent Forge is reachable from the network. "
        "The UI has no login: whoever reaches it can use your projects, keys and mailboxes "
        "and run the flows' scripts on this computer."
    )


def start_router() -> subprocess.Popen | None:
    """The VAF Router of VAF_ROUTER_CONFIG as a process beside VAF, once it
    listens; None without the setting. A wrong file stops the start: VAF
    would otherwise talk to a router that is not there."""
    if not settings.ROUTER_CONFIG:
        return None
    from vaf_router.config import ConfigError, load

    from visual_agent_forge.cli_router import router_command, router_file

    path = router_file()
    try:
        config = load(path)
    except ConfigError as error:
        print(f"VAF_ROUTER_CONFIG: {error}", file=sys.stderr)
        sys.exit(2)
    own = urlsplit(settings.OLLAMA_URL)
    if own.port != config.port or own.hostname not in ("localhost", "127.0.0.1", "::1", config.host):
        print(f"⚠️  The router listens on {config.listen_url}, but OLLAMA_HOST is {settings.OLLAMA_URL}: "
              f"VAF does not use the router. Set OLLAMA_HOST={config.listen_url}.", file=sys.stderr)
    process = subprocess.Popen(router_command(path))
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline and process.poll() is None:
        try:
            socket.create_connection((config.host, config.port), timeout=0.5).close()
            return process
        except OSError:
            time.sleep(0.2)
    process.terminate()
    print(f"The VAF Router did not start on {config.listen_url} (see above).", file=sys.stderr)
    sys.exit(2)


def main() -> None:
    print("🚀 Starting Visual Agent Forge...")
    router = start_router()
    try:
        _run()
    finally:
        if router is not None:
            router.terminate()
            router.wait(timeout=10)


def _run() -> None:
    try:
        write_env_example()  # all app settings with their defaults, next to the .env
    except OSError as error:
        print(f"   Could not write {settings.DIR / '.env.example'}: {error}", file=sys.stderr)

    # Ollama and the configured models; in a terminal missing models can be
    # pulled right away. VAF also starts without them (the UI shows a banner).
    try:
        setup_check.first_start(interactive=sys.stdin.isatty())
    except KeyboardInterrupt:
        print("\n   Skipped; pull later with 'vaf setup' or in the UI.")
    print()
    if warning := exposure_warning():
        print(warning + "\n", file=sys.stderr)

    try:
        result = subprocess.run(server_command())
    except KeyboardInterrupt:
        print("\n👋 Visual Agent Forge stopped.")
        sys.exit(0)
    if result.returncode != 0:
        # uvicorn has printed why (e.g. the port is in use); no traceback on top
        print(f"\nVisual Agent Forge stopped (exit code {result.returncode}).", file=sys.stderr)
        sys.exit(result.returncode)


if __name__ == "__main__":
    main()
