import re
from pathlib import Path
from typing import Annotated, Any

from pydantic import Field
from pypdf import PdfReader

from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.ocr_service import ocr_service

MAX_FILE_SIZE_MB = 50
MAX_PREVIEW_PAGES = 3
MAX_CHARS_PER_PAGE = 3000  # Verhindert Context-Window-Overflows
MIN_TEXT_THRESHOLD_CHARS = 20  # Trigger for OCR fallback


def _get_page_text_with_ocr_fallback(reader: PdfReader, page_idx: int, pdf_path: Path) -> str:
    """Extracts text from a PDF page using pypdf, falling back to OCR for scanned pages."""
    native_text = (reader.pages[page_idx].extract_text() or "").strip()

    # If native text layer contains sufficient content, return immediately
    if len(native_text) >= MIN_TEXT_THRESHOLD_CHARS:
        return native_text

    # Lazy OCR fallback for scanned or image-only pages (1-indexed page number)
    try:
        ocr_text = ocr_service.extract_text_from_pdf_page(pdf_path, page_idx + 1)
        if ocr_text and len(ocr_text.strip()) > 0:
            return f"[OCR Extracted]\n{ocr_text.strip()}"
    except Exception:
        # Pass silently and fall back to whatever native text was available
        pass

    return native_text or "[No readable text on this page]"


@ollama_tool(
    name="analyze_pdf_file",
    description=(
        "Use this tool whenever the user asks about the content of a PDF file "
        "or mentions a PDF document (e.g., 'StreamlitPython.pdf'). "
        "It reads local PDFs relative to the active work directory or knowledge directory."
    )
)
def analyze_pdf_file(
    _project: ProjectContext,
    file_path: Annotated[
        str,
        Field(description="The filename (e.g. 'StreamlitPython.pdf') or relative path within the work or knowledge directory.")
    ],
    pages: Annotated[
        list[int] | str | None,
        Field(
            default=None,
            description="Optional list of page numbers to extract, e.g. [8, 9] or '8, 9, 10'"
        )
    ] = None,
) -> str:
    """Reads and analyzes a local PDF file using pypdf with OCR fallback and security checks."""

    # 1. Sicherstellen, dass Verzeichnisse als Path-Objekte vorliegen
    raw_work_dir = _project.workbench_dir
    raw_knowledge_dir = _project.knowledge_dir

    work_dir = Path(raw_work_dir).resolve()
    knowledge_dir = Path(raw_knowledge_dir).resolve()

    # 2. Tolerantes Page-Parsing & Typ-Garantie
    parsed_pages: list[int] | None = None

    if isinstance(pages, str):
        parsed_pages = [int(n) for n in re.findall(r'\d+', pages)]
    elif isinstance(pages, list):
        parsed_pages = [int(p) for p in pages if str(p).isdigit()]

    try:
        input_path = Path(file_path)

        # 3. Pfad-Auflösung: Relativ zu work_dir ODER knowledge_dir
        if input_path.is_absolute():
            path = input_path.resolve()
        else:
            candidate_work = (work_dir / input_path).resolve()
            candidate_knowledge = (knowledge_dir / input_path).resolve()

            if candidate_work.exists():
                path = candidate_work
            elif candidate_knowledge.exists():
                path = candidate_knowledge
            else:
                path = candidate_work

        # 4. Security Check: Pfad MUSS in work_dir ODER knowledge_dir liegen
        if not path.is_relative_to(work_dir) and not path.is_relative_to(knowledge_dir):
            return f"Security Error: Access denied. File '{path}' is outside permitted directories."

        if not path.exists():
            return f"Error: File not found. Searched at '{work_dir / input_path}' and '{knowledge_dir / input_path}'."

        if path.suffix.lower() != ".pdf":
            return f"Error: Invalid file format '{path.suffix}'. Only .pdf files are supported."

        # 5. Dateigröße prüfen
        file_size_mb = path.stat().st_size / (1024 * 1024)
        if file_size_mb > MAX_FILE_SIZE_MB:
            return f"Error: File size ({file_size_mb:.1f} MB) exceeds limit of {MAX_FILE_SIZE_MB} MB."

        # 6. PDF einlesen
        reader = PdfReader(path)
        total_pages = len(reader.pages)

        if total_pages == 0:
            return f"Error: PDF file '{path.name}' contains no pages."

        # Metadaten extrahieren
        meta = reader.metadata or {}
        title = meta.title if meta.title else "N/A"
        author = meta.author if meta.author else "N/A"

        # 7. Fall A: Das LLM hat gezielt bestimmte Seiten angefordert
        if parsed_pages:
            extracted_texts = []
            for page_num in parsed_pages:
                if 1 <= page_num <= total_pages:
                    page_text = _get_page_text_with_ocr_fallback(reader, page_num - 1, path)
                    if len(page_text) > MAX_CHARS_PER_PAGE:
                        page_text = page_text[:MAX_CHARS_PER_PAGE] + "\n... [Text truncated]"
                    extracted_texts.append(f"--- PAGE {page_num} ---\n{page_text}")
                else:
                    extracted_texts.append(f"--- PAGE {page_num} ---\n[Error: Page number out of range (1-{total_pages})]")

            return (
                f"Extracted {len(parsed_pages)} requested page(s) from '{path.name}':\n\n"
                + "\n\n".join(extracted_texts)
            )

        # 8. Fall B: Standard-Übersicht & Vorschau der ersten Seiten
        preview_pages = min(total_pages, MAX_PREVIEW_PAGES)
        preview_texts = []

        for i in range(preview_pages):
            page_text = _get_page_text_with_ocr_fallback(reader, i, path)
            if len(page_text) > MAX_CHARS_PER_PAGE:
                page_text = page_text[:MAX_CHARS_PER_PAGE] + "\n... [Text truncated]"
            preview_texts.append(f"--- PAGE {i + 1} ---\n{page_text}")

        return (
            f"Successfully analyzed PDF file: '{path.name}'\n"
            f"• File Location: {path}\n"
            f"• File Size: {file_size_mb:.2f} MB\n"
            f"• Total Pages: {total_pages}\n"
            f"• Document Title: {title}\n"
            f"• Author: {author}\n\n"
            f"📄 Preview (First {preview_pages} Page(s)):\n"
            + "\n\n".join(preview_texts) + "\n\n"
            "💡 Note: To read other pages, call this tool with specific page numbers (e.g. pages=[4, 5])."
        )

    except Exception as e:
        return f"Error analyzing PDF file '{file_path}': {e!s}"