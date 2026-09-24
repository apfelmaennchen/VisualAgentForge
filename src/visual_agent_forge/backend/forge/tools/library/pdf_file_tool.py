"""
Visual Agent Forge - PDF Tool
=============================
Reads PDF files from the session folders or the knowledge folder: an
overview with the first pages, or selected pages. Scanned pages without a
text layer are read with OCR.

License:        SPDX-License-Identifier: MIT
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated

from pydantic import Field
from pypdf import PdfReader

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.forge.tools.path_resolver import (
    display_path,
    resolve_input_path,
)
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.schemas.tools import ToolCategory
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.ocr_service import ocr_service

MAX_PREVIEW_PAGES = 3
MAX_PAGES_PER_CALL = 10
MAX_CHARS_PER_PAGE = 3000  # keeps a single call from flooding the context window
MIN_TEXT_THRESHOLD_CHARS = 20  # less native text than this triggers OCR


def parse_pages(pages: list[int] | list[str] | str | int | None) -> list[int]:
    """Page numbers from what an LLM sends: [8, 9], "8, 9", "8-10", 8.
    Ranges are expanded; order is kept, duplicates removed."""
    if pages is None:
        return []
    if isinstance(pages, int):
        return [pages]
    text = ",".join(str(p) for p in pages) if isinstance(pages, list) else str(pages)
    result: list[int] = []
    for start, end in re.findall(r"(\d+)\s*(?:-\s*(\d+))?", text):
        first, last = int(start), int(end or start)
        if last < first:
            first, last = last, first
        for number in range(first, min(last, first + MAX_PAGES_PER_CALL * 10) + 1):
            if number not in result:
                result.append(number)
    return result


def _page_text(reader: PdfReader, page_index: int, pdf_path: Path) -> str:
    """Text of one page; OCR for scanned or image-only pages."""
    try:
        native_text = (reader.pages[page_index].extract_text() or "").strip()
    except Exception as exc:  # broken page streams should not fail the whole call
        logger.warning(f"PDF text extraction failed on page {page_index + 1}: {exc}")
        native_text = ""
    if len(native_text) >= MIN_TEXT_THRESHOLD_CHARS:
        return _truncate(native_text)

    try:
        ocr_text = (ocr_service.extract_text_from_pdf_page(pdf_path, page_index + 1) or "").strip()
    except Exception as exc:
        logger.warning(f"OCR failed on page {page_index + 1} of '{pdf_path.name}': {exc}")
        ocr_text = ""
    if ocr_text:
        return _truncate(f"[OCR Extracted]\n{ocr_text}")
    return native_text or "[No readable text on this page]"


def _truncate(text: str) -> str:
    if len(text) > MAX_CHARS_PER_PAGE:
        return text[:MAX_CHARS_PER_PAGE] + "\n... [Text truncated]"
    return text


def _open(path: Path) -> PdfReader:
    reader = PdfReader(path)
    if reader.is_encrypted:
        # Many PDFs are "encrypted" with an empty user password (print/copy
        # restrictions only); anything else cannot be read.
        try:
            if not reader.decrypt(""):
                raise ValueError
        except Exception:
            raise ValueError(f"PDF '{path.name}' is password protected.") from None
    return reader


@ollama_tool(
    category=ToolCategory.DOCUMENTS,
    name="analyze_pdf_file",
    description=(
        "Reads a PDF file from the session's work folder or the knowledge folder. "
        "Without 'pages' it returns an overview (page count, title, author) and the "
        "first pages; with 'pages' it returns those pages (max. 10 per call)."
    ),
)
def analyze_pdf_file(
    _project: ProjectContext,
    _session_id: str,
    file_path: Annotated[
        str,
        Field(description="File name (e.g. 'offer.pdf') or path relative to the work or knowledge folder."),
    ],
    pages: Annotated[
        list[int] | int | str | None,
        Field(default=None, description="Pages to read, e.g. [8, 9] or '8-10'."),
    ] = None,
) -> str:
    path = resolve_input_path(_project, _session_id, file_path, extensions={".pdf"})
    reader = _open(path)
    total_pages = len(reader.pages)
    if total_pages == 0:
        raise ValueError(f"PDF '{path.name}' contains no pages.")

    requested = parse_pages(pages)
    if requested:
        selected = requested[:MAX_PAGES_PER_CALL]
        parts = []
        for number in selected:
            if 1 <= number <= total_pages:
                parts.append(f"--- PAGE {number} ---\n{_page_text(reader, number - 1, path)}")
            else:
                parts.append(f"--- PAGE {number} ---\n[Page out of range (1-{total_pages})]")
        note = ""
        if len(requested) > MAX_PAGES_PER_CALL:
            rest = requested[MAX_PAGES_PER_CALL:]
            note = f"\n\nNote: only {MAX_PAGES_PER_CALL} pages per call; call again for pages {rest[0]}-{rest[-1]}."
        return f"Pages {', '.join(map(str, selected))} of '{path.name}' ({total_pages} pages):\n\n" + "\n\n".join(parts) + note

    meta = reader.metadata or {}
    title = getattr(meta, "title", None) or "N/A"
    author = getattr(meta, "author", None) or "N/A"
    preview_count = min(total_pages, MAX_PREVIEW_PAGES)
    preview = [f"--- PAGE {i + 1} ---\n{_page_text(reader, i, path)}" for i in range(preview_count)]
    size_mb = path.stat().st_size / (1024 * 1024)
    return (
        f"PDF file: '{path.name}'\n"
        f"• Location: {display_path(_project, path)}\n"
        f"• Size: {size_mb:.2f} MB\n"
        f"• Pages: {total_pages}\n"
        f"• Title: {title}\n"
        f"• Author: {author}\n\n"
        f"Preview (first {preview_count} page(s)):\n"
        + "\n\n".join(preview)
        + ("\n\nTo read other pages, call this tool with 'pages', e.g. pages=[4, 5]." if total_pages > preview_count else "")
    )
