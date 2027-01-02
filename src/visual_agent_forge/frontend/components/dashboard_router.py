"""
Dashboard - the VAF Router's servers
====================================
In the card of Ollama and the models: with a VAF Router, which servers
it serves, the local Gufo's and FastFlowLM's versions and what runs now;
without one, nothing (the card shows Ollama as before).
"""

from __future__ import annotations

from collections.abc import Callable

from visual_agent_forge.schemas.dashboard import OllamaStatus, RouterLocal, RouterStatus

Fact = Callable[..., None]  # DashboardUI._fact(icon, text, tooltip=None, color=...)


def local_line(name: str, local: RouterLocal) -> str:
    """'Gufo 0.45.0 (local) · running qwen4-gufo, context 32,768 · stops in 12 min'."""
    version = local.version or "version unknown"
    text = f"{name} {version} (local)"
    if local.running:
        text += f" · running {local.running}" if isinstance(local.running, str) else " · running"
        if local.context:
            text += f", context {local.context:,}"
        if local.stops_in is not None:
            text += f" · stops in {max(1, round(local.stops_in / 60))} min"
    else:
        text += " · started on demand"
    return text


def render(router: RouterStatus, ollama: OllamaStatus, fact: Fact) -> None:
    fact("hub", f"VAF Router at {router.listen}", f"Its file: {router.file}", color="positive")
    if ollama.reachable:
        version = f" {ollama.version}" if ollama.version else ""
        fact("check_circle", f"Ollama{version} at {router.ollama} · every other model", color="positive")
    else:
        fact("error", f"Ollama does not answer at {router.ollama}", ollama.error, color="negative")
    for name, local in (("Gufo", router.gufo), ("FastFlowLM", router.flm)):
        if local is None:
            continue
        running = bool(local.running)
        fact("play_circle" if running else "pause_circle_outline", local_line(name, local),
             f"{local.url} · models: {', '.join(local.models)}", color="positive" if running else "grey-6")
    for server in router.servers:
        model = f" ({server.model})" if server.model and server.model != server.name else ""
        fact("dns", f"{server.name}{model} · {server.kind} at {server.url}", color="grey-7")
