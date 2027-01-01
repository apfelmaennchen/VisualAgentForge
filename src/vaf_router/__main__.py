"""
VAF Router - Start and check
============================
`python -m vaf_router router.toml` serves; `--check` asks every server
of the file whether it answers and which context it reports, and ends.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import httpx

from vaf_router.config import ConfigError, RouterConfig, load


def check(config: RouterConfig, out=print) -> bool:
    """One line per server: reachable, and what it reports; False if any is not."""
    ok = True
    targets = [("(Ollama, every other model)", config.ollama, "ollama", None), *(
        (r.name, r.url, r.kind, r) for r in config.routes.values())]
    with httpx.Client(timeout=10) as client:
        for name, url, kind, route in targets:
            path = "/api/version" if kind == "ollama" else ("/props" if kind in ("llama-server", "gufo")
                                                           else "/v1/models")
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
                elif answer.status_code == 200:
                    detail = "answers"
                good = answer.status_code == 200
            except (httpx.HTTPError, ValueError, ConfigError) as error:
                detail, good = f"not reachable ({error})", False
            ok = ok and good
            out(f"  {'✔' if good else '✘'} {name:<28} {kind:<13} {url}  {detail}")
    return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vaf_router", description="Ollama's API in front of other servers.")
    parser.add_argument("config", type=Path, help="the router's TOML file")
    parser.add_argument("--check", action="store_true", help="ask each server whether it answers, then end")
    args = parser.parse_args(argv)
    try:
        config = load(args.config)
    except ConfigError as error:
        print(error, file=sys.stderr)
        return 2
    if args.check:
        return 0 if check(config) else 1
    serve(config)
    return 0


def serve(config: RouterConfig) -> None:
    import uvicorn

    from vaf_router.server import create_app

    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s")
    print(f"VAF Router on {config.listen_url} (Ollama: {config.ollama}; {len(config.routes)} routed model(s))")
    uvicorn.run(create_app(config), host=config.host, port=config.port, log_level="warning")


if __name__ == "__main__":
    sys.exit(main())
