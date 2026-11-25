"""
Visual Agent Forge - Webhook Trigger
====================================
A webhook trigger starts its flow when its URL is called:
`POST /api/v1/hooks/<token>`. The token is a random secret made when the
trigger is switched on; it is the only thing that protects the URL (the UI
and the rest of the API need the project's key), so it is long, compared
by its hash, never logged, and replaced on request.

What a request may do is narrow: start this one flow with inputs filled from
the request (`body`, `query`, `headers`, `text`), at most RATE_PER_MINUTE
times a minute, with a body up to MAX_BODY_BYTES. A sender that signs its
requests (GitHub, many shops) can be checked: HMAC-SHA256 of the body with
a secret from the project's .env.

VAF listens on localhost: senders on the same computer reach it directly,
others through a tunnel or reverse proxy (VAF_PUBLIC_URL shows the URL
they use).

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import secrets
import time
from collections import deque
from typing import Any
from urllib.parse import parse_qsl

from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.flows.input_resolver_service import InputResolverService
from visual_agent_forge.config import settings
from visual_agent_forge.schemas.flows import FlowTrigger

MAX_BODY_BYTES = 1024 * 1024
RATE_PER_MINUTE = 30
PATH = "/api/v1/hooks/"
# Headers a flow never sees: credentials of the sender or a proxy
HIDDEN_HEADERS = {"authorization", "cookie", "proxy-authorization", "x-api-key"}

resolver = InputResolverService()


class HookRefused(Exception):
    """The request does not start a run; `status` is the HTTP answer."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def new_token() -> str:
    return secrets.token_urlsafe(24)  # 32 characters, 192 bits


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def url(token: str) -> str:
    base = (settings.PUBLIC_URL or settings.API_URL).rstrip("/")
    return f"{base}{PATH}{token}"


def parse_body(raw: bytes, content_type: str) -> tuple[Any, str]:
    """(body, text): JSON as data, form fields as a dict, anything else as
    text."""
    text = raw.decode("utf-8", errors="replace")
    kind = (content_type or "").split(";")[0].strip().lower()
    if kind == "application/json" or kind.endswith("+json") or (not kind and text.lstrip()[:1] in "{["):
        if not text.strip():
            return {}, text
        try:
            return json.loads(text), text
        except json.JSONDecodeError as err:
            raise HookRefused(400, f"The body is not valid JSON: {err}") from None
    if kind == "application/x-www-form-urlencoded":
        return dict(parse_qsl(text, keep_blank_values=True)), text
    return text, text


def check_signature(project: ProjectContext, trigger: FlowTrigger, headers: dict[str, str], raw: bytes) -> None:
    """HMAC-SHA256 of the body with the secret from the project's .env;
    'sha256=<hex>' or plain hex."""
    spec = trigger.webhook
    if not spec or not spec.signature_header:
        return
    secret = project.get_env(spec.signature_secret or "")
    if not secret:
        raise HookRefused(500, f"The signature secret {spec.signature_secret} is not set in the project's .env.")
    given = headers.get(spec.signature_header.lower(), "").strip()
    given = given.split("=", 1)[1] if given.lower().startswith("sha256=") else given
    expected = hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
    # As bytes: compare_digest refuses str with other than ASCII letters
    if not given or not hmac.compare_digest(given.lower().encode("utf-8"), expected.encode("ascii")):
        raise HookRefused(401, "The signature does not match.")


def context(body: Any, text: str, query: dict[str, str], headers: dict[str, str]) -> dict[str, Any]:
    """What the trigger's templates see; credentials are left out."""
    visible = {name: value for name, value in headers.items() if name not in HIDDEN_HEADERS}
    return {"body": body, "text": text, "query": query, "headers": visible}


def event_key(trigger: FlowTrigger, scope: dict[str, Any]) -> str | None:
    spec = trigger.webhook
    if not spec or not spec.once_per:
        return None
    value = resolver.evaluate(spec.once_per, scope, "webhook.once_per")
    return f"hook|{value}"[:300]


def run_inputs(trigger: FlowTrigger, scope: dict[str, Any]) -> dict[str, Any]:
    return resolver.resolve_value(dict(trigger.inputs), scope, "inputs")


def label(scope: dict[str, Any]) -> str:
    body = scope.get("body")
    text = body if isinstance(body, str) else json.dumps(body, ensure_ascii=False, default=str)
    return (text or "(empty)")[:150]


class RateLimit:
    """At most RATE_PER_MINUTE requests per trigger in any minute."""

    def __init__(self) -> None:
        self._times: dict[str, deque[float]] = {}

    def allow(self, key: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        times = self._times.setdefault(key, deque())
        while times and now - times[0] > 60:
            times.popleft()
        if len(times) >= RATE_PER_MINUTE:
            return False
        times.append(now)
        return True


class MaskHookTokens(logging.Filter):
    """uvicorn's access log (VAF_ACCESS_LOG) prints request paths: the
    token of a hook URL becomes '***'."""

    _TOKEN = re.compile(r"(/api/v1/hooks/)[^/?\s]+")

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(self._TOKEN.sub(r"\1***", a) if isinstance(a, str) else a for a in record.args)
        return True


def mask_access_log() -> None:
    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, MaskHookTokens) for f in access.filters):
        access.addFilter(MaskHookTokens())
