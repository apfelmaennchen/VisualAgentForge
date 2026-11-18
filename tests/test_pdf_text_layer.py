"""PDF pages whose Markdown lost the text: a library's scan with a text
layer (pymupdf4llm leaves out text on an image) gives that layer; a page
that is only an image goes through OCR, page by page."""

from pathlib import Path

import pymupdf

from tool_helpers import run_tool, workbench  # noqa: F401
from visual_agent_forge.backend.forge.tools.library import pdf_file_tool
from visual_agent_forge.backend.services.knowledge import file_text

BODY = " ".join(f"word{i}" for i in range(120))


def _pdf(path: Path, body_pages: int = 2, image_page: bool = False) -> Path:
    """Pages with a running header and a long body; optionally a last page
    that is only an image (a scan without a text layer)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open() as doc:
        for n in range(body_pages):
            page = doc.new_page()
            page.insert_text((72, 40), "Leaven, Vol. 11", fontsize=9)
            # Each page its own text: a line on every page is a running header to the cleanup
            page.insert_textbox(pymupdf.Rect(72, 72, 540, 760), BODY.replace("word", f"p{n}w"), fontsize=8)
        if image_page:
            page = doc.new_page()
            pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 60, 80), False)
            pix.clear_with(230)
            page.insert_image(page.rect, pixmap=pix)
        doc.save(path)
    return path


def test_the_text_layer_replaces_markdown_that_lost_it(tmp_path):
    with pymupdf.open(_pdf(tmp_path / "a.pdf", body_pages=1)) as doc:
        page = doc[0]
        assert "p0w119" in file_text.fuller_page_text("Leaven, Vol. 11\n\n1", page)
        # Markdown that kept the text stays (headings, tables), links do not count as words
        kept = f"## Leaven\n\n[{BODY.replace('word', 'p0w')}](https://example.org/a/b/c)"
        assert file_text.fuller_page_text(kept, page) == kept
        assert not file_text.needs_ocr("Leaven", page)  # no image: a short page, not a scan


def test_the_index_reads_the_layer_and_ocrs_an_image_page(tmp_path, monkeypatch):
    path = _pdf(tmp_path / "scan.pdf", body_pages=2, image_page=True)
    # What pymupdf4llm gave for the library's scan: only the running header
    monkeypatch.setattr(file_text.pymupdf_rag, "to_markdown",
                        lambda doc, **_: [{"text": "Leaven, Vol. 11\n\n1"} for _ in doc])
    asked = []
    monkeypatch.setattr(file_text.ocr_service, "extract_text_from_pdf_page",
                        lambda pdf, number: asked.append(number) or "Text read from the image")
    markdown = file_text.to_markdown(path)
    # (the cleanup drops a page's first and last line as a running header when they
    # match another page's with digits ignored: the middle is the body)
    assert "p0w60" in markdown and "p1w60" in markdown and "Text read from the image" in markdown
    assert asked == [3]  # only the page without text


def test_the_pdf_tool_reads_the_layer(workbench, monkeypatch):
    _pdf(workbench.root / "s1" / "child" / "scan.pdf", body_pages=1)
    monkeypatch.setattr(pdf_file_tool, "to_markdown", lambda doc, **_: "Leaven, Vol. 11\n\n1")
    result = run_tool(pdf_file_tool.analyze_pdf_file, workbench.project, file_path="scan.pdf", pages=[1])
    assert not result.is_error and "p0w119" in result
