"""
VAF Router - The server
=======================
Speaks Ollama's API to its clients and chooses by the model name where a
request goes: a name listed in the router's file to its server (another
Ollama passed through, an OpenAI server translated), every other name to
Ollama, unchanged. /api/tags lists both, so clients show the other
servers' models beside Ollama's.

Errors name the model and the server, never a key: with servers on other
machines, 'qwen4-gufo (http://gpu-box:8081): not reachable' says where
to look.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import json
import logging
import time
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.background import BackgroundTask

from vaf_router import from_openai, to_openai
from vaf_router.config import ConfigError, Route, RouterConfig

logger = logging.getLogger("vaf_router")

# Paths whose body names a model, and the key it is under
_MODEL_PATHS = {"/api/chat", "/api/generate", "/api/embed", "/api/embeddings", "/api/show", "/api/pull",
                "/api/push", "/api/delete", "/api/create", "/api/copy"}
_HOP_HEADERS = {"host", "content-length", "connection", "transfer-encoding", "accept-encoding"}


def _error(status: int, text: str) -> JSONResponse:
    return JSONResponse({"error": text}, status_code=status)


def _server_error(route: Route, status: int, raw: bytes) -> JSONResponse:
    """The server's own error, with the model and the server named; Gufo
    says while loading how far it is."""
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
    message = raw.decode("utf-8", "replace").strip()[:500]
    if isinstance(data, dict):
        error = data.get("error")
        message = str(error.get("message") if isinstance(error, dict) else error or message)
        if data.get("message") and data["message"] != message:
            message += f": {data['message']}"
        if isinstance(data.get("progress"), (int, float)):
            message += f" ({data['progress']:.0%})"
    return _error(status, f"{route.name} ({route.url}): {message}")


def _unreachable(route_name: str, url: str, error: Exception) -> JSONResponse:
    return _error(502, f"{route_name} ({url}): not reachable ({type(error).__name__}: {error})")


def _tag_name(name: str) -> str:
    return name if ":" in name else f"{name}:latest"


def create_app(config: RouterConfig, transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    """The router for one configuration; `transport` for tests."""
    client = httpx.AsyncClient(timeout=httpx.Timeout(10.0, read=None), transport=transport)
    contexts: dict[str, int] = {}

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        await client.aclose()

    app = FastAPI(title="VAF Router", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    def _timeout(route: Route) -> httpx.Timeout:
        return httpx.Timeout(10.0, read=route.timeout or None)

    async def context_of(route: Route) -> int | None:
        """The server's context size: from the file, else from /props
        (llama-server and Gufo report it there), kept once known."""
        if route.context:
            return route.context
        if route.name in contexts:
            return contexts[route.name]
        if route.kind not in ("llama-server", "gufo"):
            return None
        try:
            response = await client.get(f"{route.url}/props", headers=route.headers(), timeout=_timeout(route))
            props = response.json() if response.status_code == 200 else {}
        except (httpx.HTTPError, ValueError):
            return None
        settings = props.get("default_generation_settings") or {}
        found = settings.get("n_ctx") or props.get("n_ctx")
        if isinstance(found, int) and found > 0:
            contexts[route.name] = found
            return found
        return None

    async def forward(request: Request, base: str, body: bytes | None = None) -> Response:
        """A request passed on to an Ollama as it is (the body changed only
        for a renamed model), its answer streamed back as it comes."""
        url = base + request.url.path + (f"?{request.url.query}" if request.url.query else "")
        headers = {k: v for k, v in request.headers.items() if k.lower() not in _HOP_HEADERS}
        content = body if body is not None else await request.body()
        try:
            upstream = await client.send(
                client.build_request(request.method, url, content=content, headers=headers), stream=True)
        except httpx.HTTPError as error:
            return _unreachable("Ollama", base, error)
        kept = {k: v for k, v in upstream.headers.items() if k.lower() in ("content-type",)}
        return StreamingResponse(upstream.aiter_bytes(), status_code=upstream.status_code, headers=kept,
                                 background=BackgroundTask(upstream.aclose))

    async def translated_chat(route: Route, body: dict[str, Any]) -> Response:
        started = time.perf_counter()
        name = str(body.get("model") or route.name)
        try:
            payload = to_openai.chat(body, route.upstream_model(), await context_of(route),
                                      thinking_history=route.kind in ("llama-server", "gufo"))
            headers = route.headers()
        except (to_openai.RequestError, ConfigError) as error:
            return _error(400, f"{route.name}: {error}")
        offered = {str((t.get("function") or {}).get("name")) for t in body.get("tools") or []}
        request = client.build_request("POST", f"{route.url}/v1/chat/completions", json=payload,
                                       headers=headers, timeout=_timeout(route))
        try:
            upstream = await client.send(request, stream=True)
        except httpx.HTTPError as error:
            return _unreachable(route.name, route.url, error)
        if upstream.status_code != 200:
            raw = await upstream.aread()
            await upstream.aclose()
            return _server_error(route, upstream.status_code, raw)
        if not payload["stream"]:
            try:
                data = json.loads(await upstream.aread())
                return JSONResponse(from_openai.chat_response(data, name, offered, started))
            except from_openai.ModelOutputError as error:
                return _error(500, str(error))
            except ValueError as error:
                return _error(502, f"{route.name} ({route.url}): no JSON in the answer ({error})")
            finally:
                await upstream.aclose()

        async def chunks():
            translator = from_openai.StreamTranslator(model=name, offered=offered, started=started)
            try:
                async for line in upstream.aiter_lines():
                    event = from_openai.parse_sse_line(line)
                    if event == "DONE":
                        break
                    if isinstance(event, dict):
                        for chunk in translator.feed(event):
                            yield json.dumps(chunk, ensure_ascii=False) + "\n"
                for chunk in translator.finish():
                    yield json.dumps(chunk, ensure_ascii=False) + "\n"
            except from_openai.ModelOutputError as error:
                yield json.dumps({"error": str(error)}) + "\n"
            except httpx.HTTPError as error:
                yield json.dumps({"error": f"{route.name} ({route.url}): the answer broke off "
                                           f"({type(error).__name__})"}) + "\n"
            finally:
                await upstream.aclose()

        return StreamingResponse(chunks(), media_type="application/x-ndjson")

    async def translated_embed(route: Route, body: dict[str, Any]) -> Response:
        started = time.perf_counter()
        try:
            payload = to_openai.embed(body, route.upstream_model())
            headers = route.headers()
        except (to_openai.RequestError, ConfigError) as error:
            return _error(400, f"{route.name}: {error}")
        try:
            upstream = await client.post(f"{route.url}/v1/embeddings", json=payload, headers=headers,
                                         timeout=_timeout(route))
        except httpx.HTTPError as error:
            return _unreachable(route.name, route.url, error)
        if upstream.status_code != 200:
            return _server_error(route, upstream.status_code, upstream.content)
        return JSONResponse(from_openai.embed_response(upstream.json(), str(body.get("model")), started))

    async def translated_show(route: Route) -> Response:
        family = route.family or route.kind
        info: dict[str, Any] = {"general.architecture": family}
        context = await context_of(route)
        if context:
            info[f"{family}.context_length"] = context
        return JSONResponse({
            "modelfile": "", "parameters": "", "template": "",
            "details": {"format": "", "family": route.family, "families": [route.family] if route.family else [],
                        "parameter_size": "", "quantization_level": ""},
            "model_info": info,
            "capabilities": list(route.capabilities),
            "remote_host": route.url,
        })

    @app.get("/api/tags")
    async def tags() -> Response:
        """Ollama's models and the routed ones; a routed name hides one of
        Ollama's of the same name, as requests for it go to the route. A
        routed name is listed as the file has it, without Ollama's ':latest':
        clients compare it with the agent's model as written."""
        models: list[dict[str, Any]] = []
        try:
            answer = await client.get(f"{config.ollama}/api/tags")
            models = list((answer.json() or {}).get("models") or []) if answer.status_code == 200 else []
        except (httpx.HTTPError, ValueError) as error:
            logger.warning("Ollama (%s) not reachable for /api/tags: %s", config.ollama, error)
        models = [m for m in models if config.route(str(m.get("name") or "")) is None]
        for route in config.routes.values():
            if route.kind == "ollama":
                try:
                    answer = await client.get(f"{route.url}/api/tags")
                    found = [m for m in (answer.json() or {}).get("models") or []
                             if str(m.get("name")) in (route.upstream_model(), _tag_name(route.upstream_model()))]
                except (httpx.HTTPError, ValueError) as error:
                    logger.warning("%s (%s) not reachable for /api/tags: %s", route.name, route.url, error)
                    found = []
                models += [{**m, "name": route.name, "model": route.name} for m in found[:1]]
            else:
                models.append({
                    "name": route.name, "model": route.name,
                    "modified_at": from_openai.now(), "size": 0, "digest": "",
                    "details": {"format": "", "family": route.family,
                                "families": [route.family] if route.family else [],
                                "parameter_size": "", "quantization_level": ""},
                    "remote_host": route.url,
                })
        return JSONResponse({"models": models})

    @app.api_route("/{path:path}", methods=["GET", "POST", "DELETE", "HEAD", "PUT"])
    async def everything(path: str, request: Request) -> Response:
        path = "/" + path
        if request.method not in ("POST", "DELETE") or path not in _MODEL_PATHS:
            return await forward(request, config.ollama)
        raw = await request.body()
        try:
            body = json.loads(raw) if raw else {}
        except ValueError:
            return await forward(request, config.ollama, raw)
        model = str(body.get("model") or body.get("name") or "") if isinstance(body, dict) else ""
        route = config.route(model)
        if route is None:
            return await forward(request, config.ollama, raw)
        logger.info("%s %s -> %s (%s)", path, model, route.url, route.kind)
        if route.kind == "ollama":
            renamed = {**body, **{k: route.upstream_model() for k in ("model", "name") if k in body}}
            return await forward(request, route.url, json.dumps(renamed).encode())
        if path == "/api/chat":
            return await translated_chat(route, body)
        if path == "/api/embed":
            return await translated_embed(route, body)
        if path == "/api/show":
            return await translated_show(route)
        return _error(400, f"'{route.name}' is served by {route.url} ({route.kind}): {path} is not available "
                           "for it through the router (chat, embed and show are).")

    return app
