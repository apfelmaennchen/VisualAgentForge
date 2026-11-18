"""
Visual Agent Forge - PDF Tool
=============================
Reads PDF files from the session folders or the knowledge folder: an
overview with the first pages, or selected pages. Pages come as Markdown
(pymupdf4llm, like the knowledge index): headings by font size, ruled
tables as Markdown tables, so an agent sees an invoice's line items as a
table, not as loose words. A scan with a text layer gives that layer
(pymupdf4llm leaves out text on an image); scanned pages without one are
read with OCR.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated

import pymupdf
from pydantic import Field
from pymupdf4llm.helpers.pymupdf_rag import IdentifyHeaders, to_markdown

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.forge.tools.path_resolver import (
    display_path,
    resolve_input_path,
)
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.schemas.tools import ToolCategory
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.knowledge import file_text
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


def _pages_text(doc: pymupdf.Document, numbers: list[int], pdf_path: Path) -> dict[int, str]:
    """Markdown of the pages `numbers` (1-based, in range). Heading sizes
    are taken from these pages only: a call must not read a whole book."""
    try:
        headers = IdentifyHeaders(doc, pages=[n - 1 for n in numbers])
    except Exception:
        headers = None
    return {n: _page_text(doc, n - 1, pdf_path, headers) for n in numbers}


def _page_text(doc: pymupdf.Document, page_index: int, pdf_path: Path, headers: object) -> str:
    """Markdown of one page; plain text if that fails; OCR for scanned or
    image-only pages."""
    try:
        native_text = to_markdown(
            doc, pages=[page_index], hdr_info=headers, show_progress=False, ignore_images=True
        ).strip()
    except Exception as exc:  # a page it cannot lay out still has text
        logger.warning(f"PDF Markdown failed on page {page_index + 1}: {exc}")
        try:
            native_text = doc[page_index].get_text().strip()
        except Exception:  # broken page streams should not fail the whole call
            native_text = ""
    native_text = file_text.fuller_page_text(native_text, doc[page_index])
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


def _open(path: Path) -> pymupdf.Document:
    try:
        doc = pymupdf.open(path, filetype="pdf")
    except Exception as exc:
        raise ValueError(f"'{path.name}' is not a readable PDF: {exc}") from None
    # Many PDFs are "encrypted" with an empty user password (print/copy
    # restrictions only); anything else cannot be read.
    if doc.needs_pass and not doc.authenticate(""):
        doc.close()
        raise ValueError(f"PDF '{path.name}' is password protected.")
    return doc


@ollama_tool(
    category=ToolCategory.DOCUMENTS,
    name="analyze_pdf_file",
    external_content=True,
    data_note="text: the PDF's text, page by page",
    description=(
        "Reads a PDF file from the session's work folder or the knowledge folder. "
        "Without 'pages' it returns an overview (page count, title, author) and the "
        "first pages; with 'pages' it returns those pages (max. 10 per call). Pages come "
        "as Markdown: headings as #, tables as Markdown tables."
    ),
    read_only=True,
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
    with _open(path) as doc:
        return _read(_project, doc, path, parse_pages(pages))


def _read(project: ProjectContext, doc: pymupdf.Document, path: Path, requested: list[int]) -> str:
    total_pages = doc.page_count
    if total_pages == 0:
        raise ValueError(f"PDF '{path.name}' contains no pages.")

    if requested:
        selected = requested[:MAX_PAGES_PER_CALL]
        texts = _pages_text(doc, [n for n in selected if 1 <= n <= total_pages], path)
        parts = []
        for number in selected:
            if number in texts:
                parts.append(f"--- PAGE {number} ---\n{texts[number]}")
            else:
                parts.append(f"--- PAGE {number} ---\n[Page out of range (1-{total_pages})]")
        note = ""
        if len(requested) > MAX_PAGES_PER_CALL:
            rest = requested[MAX_PAGES_PER_CALL:]
            note = f"\n\nNote: only {MAX_PAGES_PER_CALL} pages per call; call again for pages {rest[0]}-{rest[-1]}."
        return f"Pages {', '.join(map(str, selected))} of '{path.name}' ({total_pages} pages):\n\n" + "\n\n".join(parts) + note

    meta = doc.metadata or {}
    title = meta.get("title") or "N/A"
    author = meta.get("author") or "N/A"
    preview_count = min(total_pages, MAX_PREVIEW_PAGES)
    texts = _pages_text(doc, list(range(1, preview_count + 1)), path)
    preview = [f"--- PAGE {n} ---\n{text}" for n, text in texts.items()]
    size_mb = path.stat().st_size / (1024 * 1024)
    return (
        f"PDF file: '{path.name}'\n"
        f"• Location: {display_path(project, path)}\n"
        f"• Size: {size_mb:.2f} MB\n"
        f"• Pages: {total_pages}\n"
        f"• Title: {title}\n"
        f"• Author: {author}\n\n"
        f"Preview (first {preview_count} page(s)):\n"
        + "\n\n".join(preview)
        + ("\n\nTo read other pages, call this tool with 'pages', e.g. pages=[4, 5]." if total_pages > preview_count else "")
    )
