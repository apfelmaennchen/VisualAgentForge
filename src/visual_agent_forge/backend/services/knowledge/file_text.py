"""
Visual Agent Forge - A File as Markdown
=======================================
One conversion for every file VAF reads as text: the knowledge index
(which chunks it) and the tool read_file (which hands it to an agent or a
flow). PDFs with pymupdf4llm, OCR for scanned ones; OpenDocument text,
spreadsheets and presentations with odf_reader; Word, PowerPoint, Excel,
CSV, HTML and e-books with markitdown; Markdown and text as they are.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import pymupdf
from markitdown import MarkItDown
from pymupdf4llm.helpers import pymupdf_rag

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.services.knowledge import markdown_cleanup, odf_reader
from visual_agent_forge.backend.services.ocr_service import ocr_service

# markitdown marks slides with an HTML comment before the title heading
_SLIDE_MARK = re.compile(r"<!--\s*Slide number:\s*(\d+)\s*-->[ \t]*\n?(?:#[ \t]+([^\n]+))?")


def slide_headings(markdown: str) -> str:
    """The slide number goes into the slide's heading ("# Roadmap (slide 3)",
    "# Slide 4" without a title): the chunks then carry it in their heading
    path, and no chunk holds just the marker."""
    def heading(match: re.Match) -> str:
        number, title = match.group(1), (match.group(2) or "").strip()
        return f"# {title} (slide {number})" if title else f"# Slide {number}\n"
    return _SLIDE_MARK.sub(heading, markdown)


@lru_cache(maxsize=1)
def _markitdown() -> MarkItDown:
    return MarkItDown()


def to_markdown(file_path: Path) -> str:
    """The file as Markdown, its headings kept (the chunker follows them).

    PDFs: pymupdf4llm finds headings (by font size) and ruled tables;
    markitdown found neither (plain pdfminer text, tables as loose
    words). Its table search is most of the time (a 450-page test book:
    about 50 s, 5 s without tables), still well below embedding the
    book. Its "layout" mode is not used: it found fewer headings and runs
    its own OCR. Scans without a text layer go through our OCR."""
    suffix = file_path.suffix.lower()
    if suffix == ".pdf":
        with pymupdf.open(file_path) as doc:
            try:
                # Page by page: running headers and footers are found at the page edges
                pages = [page["text"] for page in pymupdf_rag.to_markdown(
                    doc, show_progress=False, ignore_images=True, page_chunks=True)]
            except Exception as err:  # a PDF it cannot lay out still has text
                logger.warning(f"{file_path.name}: no Markdown ({err}), taking its plain text.")
                pages = [page.get_text() for page in doc]
        if not "".join(pages).strip():
            return ocr_service.extract_text_from_pdf(file_path)
        return markdown_cleanup.clean_pdf(pages)
    if suffix == ".txt":
        return file_path.read_text(encoding="utf-8", errors="replace")
    if suffix == ".md":
        return markdown_cleanup.clean(file_path.read_text(encoding="utf-8", errors="replace"))
    if suffix in (".odt", ".ods", ".odp"):
        return markdown_cleanup.clean(odf_reader.to_markdown(file_path))
    # Spreadsheets: one heading per sheet, each a Markdown table (the
    # chunker repeats its header row in every piece); slides: title as
    # heading, then text and speaker notes
    text_content = _markitdown().convert(str(file_path)).text_content or ""
    if suffix == ".pptx":
        text_content = slide_headings(text_content)
    return markdown_cleanup.clean(text_content)
