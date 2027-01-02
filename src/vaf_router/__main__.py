"""
VAF Router - Start and check
============================
`python -m vaf_router router.toml` serves; `--check` asks every server
of the file whether it answers and which context it reports, and ends;
`--pull NAME` downloads a model of a local Gufo or the local FastFlowLM.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import argparse
import logging
import shutil
import subprocess
import sys
from pathlib import Path

import httpx

from vaf_router.config import ConfigError, RouterConfig, load


def _podman(args: list[str]) -> tuple[int, str]:
    try:
        done = subprocess.run(["podman", *args], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as error:
        return 127, str(error)
    return done.returncode, (done.stdout or done.stderr).strip()


def check_local(config: RouterConfig, out=print, podman=_podman) -> bool:
    """The local Gufo models: podman there, the image pulled (else the first
    start pulls it, which takes long), and which one runs now."""
    routes = config.local_routes
    if not routes:
        return True
    if shutil.which("podman") is None and podman is _podman:
        for route in routes:
            out(f"  ✘ {route.name:<28} {'gufo (local)':<13} podman not found (the router runs Gufo with it)")
        return False
    code, _ = podman(["image", "exists", config.gufo.image])
    image = "image there" if code == 0 else f"image not pulled yet (the first start pulls {config.gufo.image})"
    code, running = podman(["ps", "--filter", "name=^vaf-router-gufo$", "--format",
                            '{{index .Labels "vaf-router.model"}}'])
    for route in routes:
        state = "running now" if code == 0 and running == route.name else "started on demand"
        limit = f"up to {route.context}" if route.context else "no limit"
        out(f"  ✔ {route.name:<28} {'gufo (local)':<13} {route.gufo_model}, context from num_ctx ({limit}), "
            f"{state}; {image}")
    return True


def check(config: RouterConfig, out=print) -> bool:
    """One line per server: reachable, and what it reports; False if any is not."""
    ok = True
    targets = [("(Ollama, every other model)", config.ollama, "ollama", None), *(
        (r.name, r.url, r.kind, r) for r in config.routes.values() if not r.local and not r.local_flm)]
    with httpx.Client(timeout=10) as client:
        for name, url, kind, route in targets:
            path = "/api/version" if kind == "ollama" else ("/props" if kind in ("llama-server", "gufo")
                                                           else "/v1/models")
            if kind == "flm" and route:
                path = f"/v1/models/{route.upstream_model()}"
            try:
                headers = route.headers() if route else {}
                answer = client.get(url + path, headers=headers)
                detail = f"HTTP {answer.status_code}"
                if answer.status_code == 200 and kind == "ollama":
                    detail = f"Ollama {answer.json().get('version', '?')}"
                elif answer.status_code == 200 and path == "/props":
                    data = answer.json()
                    n_ctx = (data.get("default_generation_settings") or {}).get("n_ctx") or data.get("n_ctx")
                    detail = f"context {n_ctx or '?'}"
                elif answer.status_code == 200 and kind == "flm":
                    data = answer.json()
                    detail = (f"{data.get('id')} on the {data.get('device', '?')}, context "
                              f"{data.get('context_length', '?')}, "
                              f"{'installed' if data.get('installed') else 'NOT installed (flm pull)'}")
                elif answer.status_code == 200:
                    detail = "answers"
                elif answer.status_code == 404 and kind == "flm":
                    detail = "FastFlowLM does not know this model"
                good = answer.status_code == 200 and not (kind == "flm" and not answer.json().get("installed"))
            except (httpx.HTTPError, ValueError, ConfigError) as error:
                detail, good = f"not reachable ({error})", False
            ok = ok and good
            out(f"  {'✔' if good else '✘'} {name:<28} {kind:<13} {url}  {detail}")
    return check_local(config, out) and check_local_flm(config, out) and ok


def check_local_flm(config: RouterConfig, out=print) -> bool:
    """The models of the local FastFlowLM: flm installed, and, if it runs
    now, what it says of each (else the first request starts it)."""
    routes = config.flm_routes
    if not routes:
        return True
    if not shutil.which(config.flm.command):
        for route in routes:
            out(f"  ✘ {route.name:<28} {'flm (local)':<13} {config.flm.command} not found (FastFlowLM installed?)")
        return False
    ok = True
    with httpx.Client(timeout=10) as client:
        for route in routes:
            model = route.upstream_model()
            try:
                answer = client.get(f"{config.flm.url}/v1/models/{model}")
            except httpx.HTTPError:
                out(f"  ✔ {route.name:<28} {'flm (local)':<13} {model}, flm serve started on demand "
                    f"(port {config.flm.port}; not running now)")
                continue
            data = answer.json() if answer.status_code == 200 else {}
            good = bool(data.get("installed"))
            ok = ok and good
            detail = (f"on the {data.get('device', '?')}, context {data.get('context_length', '?')}, installed"
                      if good else f"NOT installed (vaf router --pull {route.name})" if data
                      else "FastFlowLM does not know this model")
            out(f"  {'✔' if good else '✘'} {route.name:<28} {'flm (local)':<13} {model} {detail}")
    return ok


def pull_model(config: RouterConfig, name: str, out=print) -> int:
    route = config.route(name)
    if route is not None and route.local_flm:
        from vaf_router import local_flm

        return 0 if local_flm.pull(config.flm, route, out) else 1
    if route is None or not route.local:
        local = ", ".join(r.name for r in [*config.local_routes, *config.flm_routes]) or "none"
        out(f"'{name}': --pull downloads only for a local Gufo or FastFlowLM (a gufo or flm model without url); "
            f"the local ones in {config.source}: {local}.")
        return 2
    from vaf_router.local_gufo import pull

    return 0 if pull(config.gufo, route, out) else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vaf_router", description="Ollama's API in front of other servers.")
    parser.add_argument("config", type=Path, help="the router's TOML file")
    parser.add_argument("--check", action="store_true", help="ask each server whether it answers, then end")
    parser.add_argument("--pull", metavar="NAME", help="download a local Gufo or FastFlowLM model of the file, then end")
    args = parser.parse_args(argv)
    try:
        config = load(args.config)
    except ConfigError as error:
        print(error, file=sys.stderr)
        return 2
    if args.pull:
        return pull_model(config, args.pull)
    if args.check:
        return 0 if check(config) else 1
    serve(config)
    return 0


def serve(config: RouterConfig) -> None:
    import uvicorn

    from vaf_router.server import create_app

    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s")
    local = f"; local Gufo on port {config.gufo.port}, started on demand" if config.local_routes else ""
    if config.flm_routes:
        local += f"; local FastFlowLM on port {config.flm.port}, started on demand"
    print(f"VAF Router on {config.listen_url} (Ollama: {config.ollama}; {len(config.routes)} routed model(s){local})")
    uvicorn.run(create_app(config), host=config.host, port=config.port, log_level="warning")


if __name__ == "__main__":
    sys.exit(main())
