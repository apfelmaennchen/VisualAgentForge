"""analyze_pdf_file and ocr_image_file: path rules, parsing, robustness."""

import pytest

from tool_helpers import make_pdf, run_tool, workbench  # noqa: F401
from visual_agent_forge.backend.forge.tools.library import pdf_file_tool
from visual_agent_forge.backend.forge.tools.library.ocr_image_tool import ocr_image_file
from visual_agent_forge.backend.forge.tools.library.pdf_file_tool import (
    analyze_pdf_file,
    parse_pages,
)

LONG = "This is page {n} with enough text for the native text layer."


@pytest.fixture
def pdfs(workbench):
    own = workbench.root / "s1" / "child"
    make_pdf(own / "report.pdf", [LONG.format(n=n) for n in range(1, 6)])
    make_pdf(workbench.root / "s2" / "foreign.pdf", [LONG.format(n=1)])
    make_pdf(workbench.outside / "outside.pdf", [LONG.format(n=1)])
    make_pdf(workbench.project.knowledge_dir / "manuals" / "manual.pdf", [LONG.format(n=1)])
    return workbench


@pytest.mark.parametrize(
    "raw, expected",
    [
        ([8, 9], [8, 9]),
        ("8, 9, 10", [8, 9, 10]),
        ("8-10", [8, 9, 10]),
        ("3, 1-2, 3", [3, 1, 2]),
        (7, [7]),
        (None, []),
        ("none", []),
    ],
)
def test_parse_pages(raw, expected):
    assert parse_pages(raw) == expected


def test_overview_and_selected_pages(pdfs):
    overview = run_tool(analyze_pdf_file, pdfs.project, file_path="report.pdf")
    assert not overview.is_error
    assert "Pages: 5" in overview and "PAGE 3" in overview and "PAGE 4" not in overview
    assert "workbench/s1/child/report.pdf" in overview
    assert str(pdfs.root) not in overview  # no absolute server paths

    pages = run_tool(analyze_pdf_file, pdfs.project, file_path="report.pdf", pages="4-5, 9")
    assert "page 4 with" in pages and "page 5 with" in pages
    assert "PAGE 9 ---\n[Page out of range (1-5)]" in pages


def test_page_limit_per_call(pdfs, monkeypatch):
    monkeypatch.setattr(pdf_file_tool, "MAX_PAGES_PER_CALL", 2)
    result = run_tool(analyze_pdf_file, pdfs.project, file_path="report.pdf", pages=[1, 2, 3, 4])
    assert "PAGE 3" not in result and "call again for pages 3-4" in result


def test_knowledge_folder_is_readable(pdfs):
    for path in ("manuals/manual.pdf", "knowledge/manuals/manual.pdf"):
        result = run_tool(analyze_pdf_file, pdfs.project, file_path=path)
        assert not result.is_error, result
        assert "knowledge/manuals/manual.pdf" in result


@pytest.mark.parametrize("path", ["../../s2/foreign.pdf", "s2/foreign.pdf", "{outside}/outside.pdf"])
def test_other_sessions_and_outside_are_blocked(pdfs, path):
    result = run_tool(analyze_pdf_file, pdfs.project, file_path=path.format(outside=pdfs.outside))
    assert result.is_error and "not found" in result


def test_wrong_type_and_broken_files(pdfs):
    assert "Unsupported file type" in run_tool(analyze_pdf_file, pdfs.project, file_path="c.txt")
    broken = pdfs.root / "s1" / "child" / "broken.pdf"
    broken.write_bytes(b"%PDF-1.4 this is not a pdf")
    result = run_tool(analyze_pdf_file, pdfs.project, file_path="broken.pdf")
    assert result.is_error


def test_pages_come_as_markdown(pdfs):
    import pymupdf

    path = pdfs.root / "s1" / "child" / "invoice.pdf"
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((72, 72), "Invoice 2026-17", fontsize=22)
        page.insert_text((72, 110), "Thank you for your order. " * 3, fontsize=10)
        for row, cells in enumerate((("Item", "Price"), ("Workshop", "900"))):
            for col, cell in enumerate(cells):
                rect = pymupdf.Rect(72 + col * 120, 150 + row * 20, 192 + col * 120, 170 + row * 20)
                page.draw_rect(rect)
                page.insert_textbox(rect + (3, 3, 0, 0), cell, fontsize=10)
        doc.save(path)
    result = run_tool(analyze_pdf_file, pdfs.project, file_path="invoice.pdf", pages=[1])
    assert "# Invoice 2026-17" in result  # the heading, by its font size
    assert "|Workshop|900|" in result.replace(" ", "")  # line items as a table, not loose words


def test_encrypted_pdf(pdfs):
    import pymupdf

    path = pdfs.root / "s1" / "child" / "locked.pdf"
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 72), LONG.format(n=1))
        doc.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="secret", owner_pw="owner")
    result = run_tool(analyze_pdf_file, pdfs.project, file_path="locked.pdf")
    assert result.is_error and "password protected" in result

    # Encrypted with an empty user password (print/copy restrictions only): readable
    open_path = pdfs.root / "s1" / "child" / "restricted.pdf"
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 72), LONG.format(n=1))
        doc.save(open_path, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="", owner_pw="owner")
    readable = run_tool(analyze_pdf_file, pdfs.project, file_path="restricted.pdf")
    assert not readable.is_error and "page 1 with" in readable


def test_scanned_page_uses_ocr(pdfs, monkeypatch):
    make_pdf(pdfs.root / "s1" / "child" / "scan.pdf", [""])
    calls = []

    def fake_ocr(path, page):
        calls.append(page)
        return "Recognised by OCR"

    monkeypatch.setattr(pdf_file_tool.ocr_service, "extract_text_from_pdf_page", fake_ocr)
    result = run_tool(analyze_pdf_file, pdfs.project, file_path="scan.pdf")
    assert calls == [1] and "[OCR Extracted]\nRecognised by OCR" in result


# --- OCR -------------------------------------------------------------------------


def _text_image(path, text):
    import pymupdf

    with pymupdf.open() as doc:
        page = doc.new_page(width=400, height=120)
        page.insert_text((20, 70), text, fontsize=32)
        page.get_pixmap(dpi=150).save(path)
    return path


def test_ocr_reads_text_from_an_image(workbench):
    _text_image(workbench.root / "s1" / "child" / "sign.png", "HELLO 2026")
    result = run_tool(ocr_image_file, workbench.project, file_path="sign.png")
    assert not result.is_error, result
    assert "HELLO" in result and "2026" in result


def test_ocr_rules(workbench):
    _text_image(workbench.root / "s2" / "foreign.png", "SECRET")
    assert run_tool(ocr_image_file, workbench.project, file_path="../../s2/foreign.png").is_error
    assert "Unsupported file type" in run_tool(ocr_image_file, workbench.project, file_path="c.txt")
