"""
Visual Agent Forge - Sub-Agent Tool
===================================
Runs another agent (e.g. image_analyzer) for one self-contained task and
returns its answer. The sub-agent starts with a fresh context, so the
calling agent decides what it hands over and keeps its own context small.

- The sub-agent runs in a sub-session of the caller (<session>/sub_<id>),
  so its turns stay separate, but it works with the caller's files and
  rights: the caller's session folder including sub-folders, changes to
  shared files in place, new files next to the caller's (see
  path_resolver.file_session_id).
- Images are file names (path rules apply: session folders or knowledge
  folder, image types, size limit) or base64 data.
- Nesting is limited to MAX_DEPTH levels.

License:        SPDX-License-Identifier: MIT
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import json
import re
import uuid
from typing import Annotated, Any

from pydantic import Field

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import (
    JobExecutionFactory,
)
from visual_agent_forge.backend.forge.tools.path_resolver import resolve_input_path
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.job_service import run_agent_worker

MAX_DEPTH = 2
MAX_IMAGES = 10
MAX_IMAGE_MB = 20
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}

_BASE64 = re.compile(r"^[A-Za-z0-9+/=\s]+$")


def is_base64_image(value: str) -> bool:
    """Data URI or a long raw base64 string (not a file name)."""
    if value.startswith("data:image/"):
        return True
    return len(value) > 100 and "." not in value[-6:] and bool(_BASE64.match(value))


def sub_agent_depth(session_id: str) -> int:
    return sum(1 for part in session_id.split("/") if part.startswith("sub_"))


def resolve_images(project: ProjectContext, session_id: str, images: list[str]) -> list[str]:
    if len(images) > MAX_IMAGES:
        raise ValueError(f"At most {MAX_IMAGES} images per call.")
    resolved = []
    for image in images:
        value = str(image).strip()
        if is_base64_image(value):
            if len(value) > MAX_IMAGE_MB * 1024 * 1024 * 4 // 3:
                raise ValueError(f"Base64 image exceeds {MAX_IMAGE_MB} MB.")
            # Ollama expects the bare base64 payload
            resolved.append(value.split(",", 1)[1] if value.startswith("data:") else value)
        else:
            path = resolve_input_path(project, session_id, value, extensions=IMAGE_EXTENSIONS, max_mb=MAX_IMAGE_MB)
            resolved.append(str(path))
    return resolved


@ollama_tool(
    name="run_sub_agent",
    description=(
        "Runs a specialised agent (e.g. image_analyzer) on one self-contained task and "
        "returns its answer. The sub-agent does not see your conversation: put everything "
        "it needs into the prompt, and pass images as file names."
    ),
)
async def run_sub_agent(
    _project: ProjectContext,
    _session_id: str,
    prompt: Annotated[
        str,
        Field(
            description=(
                "Complete, precise task for the sub-agent (a local LLM): include all details, "
                "what to look at and the structure of the answer you need."
            )
        ),
    ],
    agent: Annotated[
        str,
        Field(default="default_agent", description="Agent to run, e.g. 'image_analyzer'"),
    ] = "default_agent",
    images: Annotated[
        list[str] | None,
        Field(
            default=None,
            description="Optional image file names from the work or knowledge folder, or base64 data.",
        ),
    ] = None,
    _approve: Any = None,
) -> str:
    if not str(prompt or "").strip():
        raise ValueError("The sub-agent needs a prompt.")
    if sub_agent_depth(_session_id) >= MAX_DEPTH:
        raise RuntimeError(
            f"Sub-agents can be nested at most {MAX_DEPTH} levels deep; answer this task yourself."
        )

    resolved_images = resolve_images(_project, _session_id, images or [])
    sub_session_id = f"{_session_id}/sub_{uuid.uuid4().hex[:8]}"
    job_ctx = JobExecutionFactory.resolve_job(
        project=_project,
        session_id=sub_session_id,
        agent_id=agent or "default_agent",
        prompt=prompt,
        images=resolved_images or None,
        isolated=True,
    )
    # Approvals of the sub-agent are asked in the calling job (visible to the user)
    job_ctx.approve = _approve
    logger.info(f"Running sub-agent '{job_ctx.agent_id}' (job {job_ctx.job_id}, session {sub_session_id})")

    result = await run_agent_worker(job_ctx)
    if isinstance(result, (dict, list)):
        return json.dumps(result, ensure_ascii=False)
    return str(result or "")
