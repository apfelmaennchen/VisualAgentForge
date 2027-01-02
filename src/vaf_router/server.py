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

A local Gufo (a gufo model without url) is started on demand by
local_gufo.py; /api/ps lists it beside Ollama's loaded models, and
Ollama's way to load and unload (/api/generate without a prompt, with
keep_alive 0 to unload) starts and stops it.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.background import BackgroundTask

from vaf_router import from_openai, to_openai
from vaf_router.config import ConfigError, Route, RouterConfig
from vaf_router.local_flm import LocalFlm, LocalFlmError
from vaf_router.local_gufo import Lease, LocalGufo, LocalGufoError
from vaf_router.status import PATH as STATUS_PATH
from vaf_router.status import Status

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


def create_app(config: RouterConfig, transport: httpx.AsyncBaseTransport | None = None,
               gufo: LocalGufo | None = None, flm: LocalFlm | None = None) -> FastAPI:
    """The router for one configuration; `transport`, `gufo` and `flm` for tests."""
    client = httpx.AsyncClient(timeout=httpx.Timeout(10.0, read=None), transport=transport)
    contexts: dict[str, int] = {}
    flm_models: dict[str, dict[str, Any]] = {}
    if gufo is None and config.local_routes:
        gufo = LocalGufo(config.gufo, config.ollama, client)
    if flm is None and config.flm_routes:
        flm = LocalFlm(config.flm, client)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        watchers = [asyncio.create_task(local.watch()) for local in (gufo, flm) if local]
        yield
        for watcher in watchers:
            watcher.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await watcher
        if gufo:
            await gufo.shutdown()
        if flm:
            await flm.shutdown()
        await client.aclose()

    app = FastAPI(title="VAF Router", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    def _timeout(route: Route) -> httpx.Timeout:
        return httpx.Timeout(10.0, read=route.timeout or None)

    async def context_of(route: Route) -> int | None:
        """The server's context size: from the file, else from /props
        (llama-server and Gufo report it there), kept once known. A local
        Gufo's is the one it runs with (it is loaded while a request holds it)."""
        if route.local:
            return gufo.context if gufo and gufo.loaded == route.name else (route.context or None)
        if route.context:
            return route.context
        if route.name in contexts:
            return contexts[route.name]
        if route.kind == "flm":
            found = (await flm_model(route)).get("context_length")
            if isinstance(found, int) and found > 0:
                contexts[route.name] = found
                return found
            return None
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

    async def flm_model(route: Route) -> dict[str, Any]:
        """FastFlowLM's record of the model (context, capabilities), kept
        once read; {} if it does not answer."""
        if route.name in flm_models:
            return flm_models[route.name]
        try:
            answer = await client.get(f"{route.url}/v1/models/{route.upstream_model()}", headers=route.headers(),
                                      timeout=_timeout(route))
            record = answer.json() if answer.status_code == 200 else {}
        except (httpx.HTTPError, ValueError):
            return {}
        if isinstance(record, dict) and record:
            flm_models[route.name] = record
            return record
        return {}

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
        if upstream.status_code == 404 and base == config.ollama and request.url.path in _MODEL_PATHS:
            return await _not_found(upstream)
        kept = {k: v for k, v in upstream.headers.items() if k.lower() in ("content-type",)}
        return StreamingResponse(upstream.aiter_bytes(), status_code=upstream.status_code, headers=kept,
                                 background=BackgroundTask(upstream.aclose))

    async def _not_found(upstream: httpx.Response) -> Response:
        """Ollama does not know the name: with a router in front it may be a
        name mistyped from the router's file, so the error names the file and
        its models (else a client only says 'pull it')."""
        raw = await upstream.aread()
        await upstream.aclose()
        try:
            text = str(json.loads(raw).get("error") or "")
        except (ValueError, AttributeError):
            text = raw.decode("utf-8", "replace").strip()
        names = ", ".join(config.routes) or "none"
        return _error(404, f"{text or 'model not found'}; not in Ollama ({config.ollama}) nor in the router's "
                           f"file {config.source} (its models: {names})")

    async def translated_chat(route: Route, body: dict[str, Any], lease: Lease | None = None) -> Response:
        """`lease`: a local Gufo's or FastFlowLM's, released when the answer is through."""
        load = lease.load if lease else 0.0
        started = time.perf_counter() - load  # Ollama's total_duration includes the load
        name = str(body.get("model") or route.name)
        try:
            response = await _chat(route, body, name, started, load, lease)
        except BaseException:
            if lease:
                await lease.release()
            raise
        if lease and not isinstance(response, StreamingResponse):
            await lease.release()
        return response

    async def _chat(route: Route, body: dict[str, Any], name: str, started: float, load: float,
                    lease: Lease | None) -> Response:
        try:
            payload = to_openai.chat(body, route.upstream_model(), await context_of(route),
                                      thinking_history=route.kind in ("llama-server", "gufo", "flm"),
                                      flm=route.kind == "flm")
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
                return JSONResponse(from_openai.chat_response(data, name, offered, started, load))
            except from_openai.ModelOutputError as error:
                return _error(500, str(error))
            except ValueError as error:
                return _error(502, f"{route.name} ({route.url}): no JSON in the answer ({error})")
            finally:
                await upstream.aclose()

        async def done() -> None:
            await upstream.aclose()
            if lease:
                await lease.release()

        async def chunks():
            translator = from_openai.StreamTranslator(model=name, offered=offered, started=started, load=load)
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
                await done()

        # done() also as background: a client gone before the first chunk
        # never runs the generator's finally (the lease releases once)
        return StreamingResponse(chunks(), media_type="application/x-ndjson", background=BackgroundTask(done))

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
        # A local Gufo: its limit, as Ollama reports the model's; the context
        # it runs with now is in /api/ps, as with Ollama
        context = (route.context or None) if route.local else await context_of(route)
        if context:
            info[f"{family}.context_length"] = context
        capabilities = list(route.capabilities)
        if route.kind == "flm" and not capabilities:
            capabilities = [str(c) for c in (await flm_model(route)).get("capabilities") or ["completion"]]
        return JSONResponse({
            "modelfile": "", "parameters": "", "template": "",
            "details": {"format": "", "family": route.family, "families": [route.family] if route.family else [],
                        "parameter_size": "", "quantization_level": ""},
            "model_info": info,
            "capabilities": capabilities,
            "remote_host": route.url,
        })

    async def local(route: Route, path: str, body: dict[str, Any]) -> Response:
        """A local Gufo: started for the request if another or none is loaded."""
        assert gufo is not None
        where = f"{route.name} (local Gufo, {route.gufo_model})"
        raw_options = body.get("options")
        options: dict[str, Any] = raw_options if isinstance(raw_options, dict) else {}
        num_ctx = options.get("num_ctx")
        if num_ctx is not None and (not isinstance(num_ctx, int) or num_ctx <= 0):
            return _error(400, f"{where}: num_ctx must be a whole number of tokens.")
        if num_ctx and route.context and num_ctx > route.context:
            return _error(400, f"{where}: num_ctx {num_ctx} is more than its limit in the router's file "
                               f"(context = {route.context}): lower the agent's num_ctx or raise the limit.")
        loads = path == "/api/generate" and not body.get("prompt") and not body.get("images")
        if path == "/api/generate" and not loads:
            return _error(400, f"'{route.name}' is served by a local Gufo: /api/generate with a prompt is not "
                               "available for it through the router (chat, embed and show are).")
        if loads and body.get("keep_alive") in (0, "0", "0s", "0m"):
            await gufo.unload()
            return JSONResponse({"model": route.name, "created_at": from_openai.now(), "response": "",
                                 "done": True, "done_reason": "unload"})
        try:
            lease = await gufo.acquire(route, num_ctx)
        except LocalGufoError as error:
            return _error(503, f"{where}: {error}")
        if loads:
            await lease.release()
            return JSONResponse({"model": route.name, "created_at": from_openai.now(), "response": "",
                                 "done": True, "done_reason": "load", "load_duration": int(lease.load * 1e9)})
        if path == "/api/embed":
            try:
                return await translated_embed(route, body)
            finally:
                await lease.release()
        return await translated_chat(route, body, lease)

    async def local_flm(route: Route, path: str, body: dict[str, Any]) -> Response:
        """The local FastFlowLM: started for the request if it does not run."""
        assert flm is not None
        where = f"{route.name} (local FastFlowLM, {route.upstream_model()})"
        loads = path == "/api/generate" and not body.get("prompt") and not body.get("images")
        if path == "/api/generate" and not loads:
            return _error(400, f"'{route.name}' is served by a local FastFlowLM: /api/generate with a prompt is "
                               "not available for it through the router (chat, embed and show are).")
        if loads and body.get("keep_alive") in (0, "0", "0s", "0m"):
            await flm.unload()
            return JSONResponse({"model": route.name, "created_at": from_openai.now(), "response": "",
                                 "done": True, "done_reason": "unload"})
        try:
            lease = await flm.acquire(route)
        except LocalFlmError as error:
            return _error(503, f"{where}: {error}")
        if loads:
            await lease.release()
            return JSONResponse({"model": route.name, "created_at": from_openai.now(), "response": "",
                                 "done": True, "done_reason": "load", "load_duration": int(lease.load * 1e9)})
        if path == "/api/show":
            await lease.release()
            return await translated_show(route)
        if path == "/api/embed":
            try:
                return await translated_embed(route, body)
            finally:
                await lease.release()
        return await translated_chat(route, body, lease)

    overview = Status(config, gufo, flm)

    @app.get(STATUS_PATH)
    async def router_status() -> Response:
        """What the router serves, for VAF's dashboard (a plain Ollama: 404)."""
        return JSONResponse(await overview.build())

    @app.get("/api/ps")
    async def ps() -> Response:
        """Ollama's loaded models and the local Gufo's, if one is loaded."""
        models: list[dict[str, Any]] = []
        try:
            answer = await client.get(f"{config.ollama}/api/ps")
            models = list((answer.json() or {}).get("models") or []) if answer.status_code == 200 else []
        except (httpx.HTTPError, ValueError) as error:
            logger.warning("Ollama (%s) not reachable for /api/ps: %s", config.ollama, error)
        route = config.routes.get(gufo.loaded or "") if gufo else None
        if gufo and route:
            idle = config.gufo.idle_stop
            left = max(0.0, idle - (time.monotonic() - gufo.last_used)) if idle else 10 * 365 * 86400
            models.append({
                "name": route.name, "model": route.name, "size": 0, "size_vram": 0, "digest": "",
                "details": {"format": "", "family": route.family, "families": [route.family] if route.family else [],
                            "parameter_size": "", "quantization_level": ""},
                "expires_at": (datetime.now(UTC) + timedelta(seconds=left)).isoformat(),
                "context_length": gufo.context, "remote_host": route.url,
            })
        return JSONResponse({"models": models})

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
        logger.info("%s %s -> %s (%s%s)", path, model, route.url, route.kind,
                    ", local, started on demand" if route.local or route.local_flm else "")
        if route.kind == "ollama":
            renamed = {**body, **{k: route.upstream_model() for k in ("model", "name") if k in body}}
            return await forward(request, route.url, json.dumps(renamed).encode())
        if route.local and gufo is not None and path in ("/api/chat", "/api/embed", "/api/generate"):
            return await local(route, path, body)
        if route.local_flm and flm is not None and path in ("/api/chat", "/api/embed", "/api/generate", "/api/show"):
            return await local_flm(route, path, body)
        if path == "/api/chat":
            return await translated_chat(route, body)
        if path == "/api/embed":
            return await translated_embed(route, body)
        if path == "/api/show":
            return await translated_show(route)
        return _error(400, f"'{route.name}' is served by {route.url} ({route.kind}): {path} is not available "
                           "for it through the router (chat, embed and show are).")

    return app
