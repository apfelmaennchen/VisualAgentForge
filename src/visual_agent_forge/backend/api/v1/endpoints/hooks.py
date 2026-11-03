"""
Visual Agent Forge - Webhook Endpoint
=====================================
`/api/v1/hooks/<token>`: the URLs of the flows' webhook triggers. The only
route without the project key: its token is the secret (see
trigger_webhook.py). Unknown and switched-off tokens get the same 404.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from visual_agent_forge.backend.services.flows import trigger_webhook
from visual_agent_forge.backend.services.flows.trigger_service import trigger_service

router = APIRouter()


@router.api_route("/{token}", methods=["POST", "GET"], summary="Call a flow's webhook trigger")
async def call_hook(token: str, request: Request) -> JSONResponse:
    if not trigger_service.knows(token):
        return JSONResponse({"error": "Not found."}, status_code=404)
    # Read at most one byte more than allowed, not whatever is sent
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > trigger_webhook.MAX_BODY_BYTES:
            return JSONResponse({"error": "The body is larger than 1 MB."}, status_code=413)
    headers = {name.lower(): value for name, value in request.headers.items()}
    try:
        status, answer = await trigger_service.receive(
            token, request.method, headers, bytes(raw), dict(request.query_params))
    except trigger_webhook.HookRefused as refused:
        return JSONResponse({"error": str(refused)}, status_code=refused.status)
    return JSONResponse(answer, status_code=status)
