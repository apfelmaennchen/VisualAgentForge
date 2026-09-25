"""The error text of a failed API response, the same in every sub-client.

FastAPI puts it into `detail`: a text (HTTPException), a list (request
validation errors) or an object (e.g. a flow check with its problems).
"""

from __future__ import annotations

import json
from typing import Any

import httpx


def error_detail(res: httpx.Response) -> Any:
    """`detail` as sent (text, list or object), else the body as text."""
    try:
        body = res.json()
    except ValueError:
        return res.text
    return body.get("detail", res.text) if isinstance(body, dict) else res.text


def error_text(res: httpx.Response) -> str:
    """`detail` as one readable line."""
    detail = error_detail(res)
    if isinstance(detail, list):  # request validation errors
        return "; ".join(str(d.get("msg", d)) if isinstance(d, dict) else str(d) for d in detail)
    if isinstance(detail, dict):
        return str(detail.get("message") or json.dumps(detail, ensure_ascii=False))
    return str(detail)
