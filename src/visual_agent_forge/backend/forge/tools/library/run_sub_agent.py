"""
Visual Agent Forge - Sub-Agent Tool
===================================
Runs another agent (e.g. vaf_image_analyzer) for one self-contained task and
returns its answer. The sub-agent starts with a fresh context, so the
calling agent decides what it hands over and keeps its own context small.

- The sub-agent runs in a sub-session of the caller (<session>/sub_<id>),
  so its turns stay separate, but it works with the caller's files and
  rights: the caller's session folder including sub-folders, changes to
  shared files in place, new files next to the caller's (see
  path_resolver.file_session_id).
- Images are file names (path rules apply: session folders or knowledge
  folder, image types, size limit) or base64 data. Models often only name
  the image in the prompt ("describe scan.png"), so image file names found
  in the prompt are attached as well: a sub-agent without tools (e.g.
  vaf_image_analyzer) could not open them otherwise.
- Nesting is limited to MAX_DEPTH levels.
- The answer ends with the knowledge the sub-agent read (files, chunks,
  sections; schemas/knowledge_sources.py): the caller can cite it, and
  the chat shows it as source chips under the caller's answer.
- No delegation without a skill: only agents that one of the caller's
  skills names (frontmatter `agents:`) can be run. The skill says when and
  how; the error names the agents the caller's skills cover.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import Annotated, Any

from pydantic import Field

from visual_agent_forge.backend.core import skill_loader
from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import resolve_job
from visual_agent_forge.backend.forge.tools.path_resolver import (
    display_path,
    resolve_input_path,
    session_dir,
)
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.schemas.tools import ToolCategory
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.db_services import get_ui_session_history
from visual_agent_forge.backend.services.job_service import run_agent_worker
from visual_agent_forge.schemas.knowledge_sources import find_sources, format_sources

MAX_DEPTH = 2
MAX_IMAGES = 10
MAX_IMAGE_MB = 20
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}

_BASE64 = re.compile(r"^[A-Za-z0-9+/=\s]+$")
_IMAGE_NAME = re.compile(
    r"[^\s'\"`<>()\[\]{},;]+\.(?:" + "|".join(e[1:] for e in sorted(IMAGE_EXTENSIONS)) + r")\b",
    re.IGNORECASE,
)


def is_base64_image(value: str) -> bool:
    """Data URI or a long raw base64 string (not a file name)."""
    if value.startswith("data:image/"):
        return True
    return len(value) > 100 and "." not in value[-6:] and bool(_BASE64.match(value))


def sub_agent_depth(session_id: str) -> int:
    return sum(1 for part in session_id.split("/") if part.startswith("sub_"))


def available_images(project: ProjectContext, session_id: str, limit: int = 20) -> list[str]:
    """Image files in the session folder (and its sub-folders), for error
    messages that let the model retry with a correct name."""
    try:
        folder = session_dir(project, session_id)
    except PermissionError:
        return []
    if not folder.is_dir():
        return []
    found = sorted(
        path for path in folder.rglob("*")
        if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
    )
    return [path.relative_to(folder).as_posix() for path in found[:limit]]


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
            continue
        try:
            path = resolve_input_path(project, session_id, value, extensions=IMAGE_EXTENSIONS, max_mb=MAX_IMAGE_MB)
        except FileNotFoundError:
            names = available_images(project, session_id)
            hint = f" Images in this session: {', '.join(names)}." if names else " This session has no images."
            raise FileNotFoundError(f"Image '{value}' not found.{hint}") from None
        resolved.append(str(path))
    return resolved


def images_in_prompt(project: ProjectContext, session_id: str, prompt: str) -> list[str]:
    """Image files the prompt names that exist for the caller (unknown
    names are ignored: they may be meant as plain text)."""
    found: list[str] = []
    for name in _IMAGE_NAME.findall(prompt or ""):
        try:
            path = resolve_input_path(project, session_id, name, extensions=IMAGE_EXTENSIONS, max_mb=MAX_IMAGE_MB)
        except (FileNotFoundError, ValueError, PermissionError):
            continue
        if str(path) not in found:
            found.append(str(path))
    return found


@ollama_tool(
    category=ToolCategory.AGENT,
    name="run_sub_agent",
    external_content=True,
    in_flows=False,
    flow_note="Use an agent step: it runs the agent with its own task and shows it in the run.",
    description=(
        "Runs a specialised agent on one self-contained task and returns its answer; only "
        "agents one of your skills names (load that skill first: it says when and how). The "
        "sub-agent does not see your conversation: put everything it needs into the prompt, "
        "and pass images as file names."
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
        Field(description="Agent to run, as a skill of yours names it, e.g. 'vaf_image_analyzer'"),
    ],
    images: Annotated[
        list[str] | None,
        Field(
            default=None,
            description="Optional image file names from the work or knowledge folder, or base64 data.",
        ),
    ] = None,
    _approve: Any = None,
    _allowed_skills: list[str] | None = None,
    _external_seen: set[str] | None = None,
) -> str:
    if not str(prompt or "").strip():
        raise ValueError("The sub-agent needs a prompt.")
    covered = skill_loader.declared_agents(Path(_project.skills_dir), _allowed_skills)
    if agent not in covered:
        if not covered:
            raise PermissionError(
                "None of your skills hands work to a sub-agent, so you cannot delegate: do the task "
                "yourself. (A skill names the agents it delegates to in its frontmatter: agents: [...].)"
            )
        listed = ", ".join(f"{name} (skill {skill})" for name, skill in sorted(covered.items()))
        raise PermissionError(
            f"No skill of yours covers the agent '{agent}'. Your skills cover: {listed}. "
            "Load that skill first and follow it."
        )
    if sub_agent_depth(_session_id) >= MAX_DEPTH:
        raise RuntimeError(
            f"Sub-agents can be nested at most {MAX_DEPTH} levels deep; answer this task yourself."
        )

    resolved_images = resolve_images(_project, _session_id, images or [])
    for path in images_in_prompt(_project, _session_id, prompt):
        if path not in resolved_images and len(resolved_images) < MAX_IMAGES:
            resolved_images.append(path)
            logger.info(f"Sub-agent: attaching {display_path(_project, Path(path))} named in the prompt")
    sub_session_id = f"{_session_id}/sub_{uuid.uuid4().hex[:8]}"
    job_ctx = resolve_job(
        project=_project,
        session_id=sub_session_id,
        agent_id=agent,
        prompt=prompt,
        images=resolved_images or None,
        isolated=True,
    )
    # Approvals of the sub-agent are asked in the calling job (visible to the user)
    job_ctx.approve = _approve
    job_ctx.nested = True
    # The prompt was written with the caller's context: outside content
    # there counts here too
    job_ctx.external_seen = {"the calling agent's context"} if _external_seen else None
    logger.info(f"Running sub-agent '{job_ctx.agent_id}' (job {job_ctx.job_id}, session {sub_session_id})")

    result = await run_agent_worker(job_ctx)
    answer = json.dumps(result, ensure_ascii=False) if isinstance(result, (dict, list)) else str(result or "")
    sources = sub_agent_sources(_project, sub_session_id)
    return f"{answer}\n\n{format_sources(sources)}" if sources else answer


def sub_agent_sources(project: ProjectContext, sub_session_id: str) -> list:
    """The knowledge the sub-agent's turn read, from its saved steps."""
    db = get_session_by_path(project.db_path)
    try:
        history = get_ui_session_history(db, session_id=sub_session_id, max_turns=1)
    finally:
        db.close()
    return find_sources([step for message in history for step in message.get("steps") or []])
