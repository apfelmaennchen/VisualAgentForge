"""
Visual Agent Forge - Sub-Agent Tool
===================================
Ollama tool implementation for executing specialized sub-agents isolated from
the primary session stream.
"""

import json
import re
import uuid
from pathlib import Path
from typing import Annotated

from pydantic import Field

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import (
    JobExecutionFactory,
)
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.job_service import run_agent_worker
from visual_agent_forge.config import settings


def _is_base64_image(s: str) -> bool:
    """Checks if a string is a Data URI or raw Base64 payload."""
    if s.startswith("data:image/"):
        return True
    # Basic heuristic: no path separators, long length, base64 character set
    if len(s) > 100 and not any(char in s for char in ["/", "\\"]) and re.match(r"^[A-Za-z0-9+/=]+$", s):
        return True
    return False


@ollama_tool(
    name="run_sub_agent.py",
    description=(
        "Use this tool to run a dedicated and highly specialized sub-agent e.g. image_analyzer."
    ),
)
async def run_sub_agent(
    _project: ProjectContext,
    _session_id: str,
    _agent_id: str,
    prompt: Annotated[
        str,
        Field(
            description=(
                "The precise task or question you want to have executed / answered."
                "Be aware that this has to be stated as a decisive prompt for a local llm."
                "Include detaíls, aspects and the structure of the answer you want to have."
            )
        ),
    ],
    agent: Annotated[
        str,
        Field(
            default="default_agent",
            description="The specialized agent e.g. image_analyzer you want to run",
        ),
    ] = settings.DEFAULT_MODEL,
    images: Annotated[
        list[str] | None,
        Field(
            default=None,
            description=(
                "Optional list of image file paths (relative to workbench, absolute paths) "
                "or Base64-encoded image strings to hand over to the sub-agent."
            ),
        ),
    ] = None,
) -> str:
    """Runs a sub-agent asynchronously with validated image paths or base64 inputs."""

    if not prompt:
        raise ValueError("Run Sub-Agent requires a 'prompt' argument.")

    resolved_images: list[str] = []
    if images:
        workbench_dir = Path(_project.workbench_dir).resolve()

        for img_str in images:
            img_str_clean = img_str.strip()

            # 1. Base64 Payload: Pass straight to Ollama
            if _is_base64_image(img_str_clean):
                resolved_images.append(img_str_clean)
                continue

            # 2. File Path Handling
            raw_path = Path(img_str_clean)

            # Check direct path (Absolute or existing relative path)
            if raw_path.is_absolute() and raw_path.is_file():
                resolved_images.append(str(raw_path.resolve()))
                continue

            # Resolve relative to workbench
            target_path = (workbench_dir / img_str_clean.lstrip("/\\")).resolve()

            if target_path.is_file():
                resolved_images.append(str(target_path))
            else:
                raise FileNotFoundError(
                    f"Image '{img_str_clean}' could not be resolved. "
                    f"Checked absolute path and workbench location '{target_path}'."
                )

    sub_session_id = f"{_session_id}:sub:{uuid.uuid4().hex[:8]}"
    # sub_session_id = f"{_session_id}/sub_agent"

    # Resolve unified JobContext via Factory
    job_ctx = JobExecutionFactory.resolve_job(
        project=_project,
        session_id=sub_session_id,
        agent_id=agent,
        prompt=prompt,
        images=resolved_images if resolved_images else None,
        isolated=True,
    )

    logger.info(f"Run Sub-Agent for agent: {job_ctx.agent_id} (Job: {job_ctx.job_id})")

    # Await background worker
    result = await run_agent_worker(job_ctx)

    if isinstance(result, (dict, list)):
        return json.dumps(result, ensure_ascii=False)

    return str(result or "")