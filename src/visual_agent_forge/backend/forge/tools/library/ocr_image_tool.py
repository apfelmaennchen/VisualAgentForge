"""
Visual Agent Forge - OCR Image Tool
===================================
Extracts text from images (screenshots, scans, receipts, diagrams) in the
session folders or the knowledge folder, using RapidOCR (ONNX, local).

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from visual_agent_forge.backend.forge.tools.path_resolver import (
    display_path,
    resolve_input_path,
)
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.schemas.tools import ToolCategory
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.ocr_service import ocr_service

MAX_IMAGE_SIZE_MB = 20
ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}
MAX_OUTPUT_CHARS = 20_000


@ollama_tool(
    category=ToolCategory.DOCUMENTS,
    name="ocr_image_file",
    external_content=True,
    data_note='text: the text found in the image',
    description=(
        "Extracts the text from an image file (.png, .jpg, .jpeg, .bmp, .webp) in the "
        "session's work folder or the knowledge folder, e.g. screenshots, scanned "
        "documents or receipts. Returns only the recognised text, not a description "
        "of the picture."
    ),
    read_only=True,
)
def ocr_image_file(
    _project: ProjectContext,
    _session_id: str,
    file_path: Annotated[
        str,
        Field(description="Image file name (e.g. 'receipt.png') or path relative to the work or knowledge folder."),
    ],
) -> str:
    path = resolve_input_path(
        _project, _session_id, file_path, extensions=ALLOWED_EXTENSIONS, max_mb=MAX_IMAGE_SIZE_MB
    )
    text = (ocr_service.extract_text_from_image(path) or "").strip()
    location = display_path(_project, path)
    if not text:
        return f"No readable text found in image '{path.name}' ({location})."
    if len(text) > MAX_OUTPUT_CHARS:
        text = text[:MAX_OUTPUT_CHARS] + "\n... [Text truncated]"
    return f"Text extracted from image '{path.name}' ({location}):\n\n{text}"
