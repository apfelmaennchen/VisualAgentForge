"""
Visual Agent Forge - OpenDocument Reader
========================================
OpenDocument files (LibreOffice, OpenOffice) as Markdown for the knowledge
index, shaped like markitdown shapes their Microsoft counterparts:

- text (.odt): headings with their level (so chunks carry their chapter),
  paragraphs, lists and tables;
- spreadsheets (.ods): one heading per sheet with its table;
- presentations (.odp): one heading per slide ("Title (slide 3)"), its
  text, then its speaker notes.

markitdown has no converters for them; odfpy is there anyway (pandas reads
.ods with it).
"""

from __future__ import annotations

from pathlib import Path

from odf import teletype
from odf.namespaces import DRAWNS, PRESENTATIONNS, TABLENS, TEXTNS
from odf.opendocument import load

_HEADING, _PARAGRAPH, _LIST, _TABLE = (TEXTNS, "h"), (TEXTNS, "p"), (TEXTNS, "list"), (TABLENS, "table")
_ITEM, _ROW, _CELL = (TEXTNS, "list-item"), (TABLENS, "table-row"), (TABLENS, "table-cell")
_COVERED = (TABLENS, "covered-table-cell")
_PAGE, _FRAME, _NOTES = (DRAWNS, "page"), (DRAWNS, "frame"), (PRESENTATIONNS, "notes")

# Spreadsheets store empty rows and columns as "repeated" (often to the end
# of the sheet); only filled ones are written out, and at most this often
MAX_REPEAT = 1000


def to_markdown(path: Path) -> str:
    doc = load(str(path))
    suffix = path.suffix.lower()
    blocks: list[str] = []
    if suffix == ".ods":
        _spreadsheet(doc.spreadsheet, blocks)
    elif suffix == ".odp":
        _presentation(doc.presentation, blocks)
    else:
        _walk(doc.text, blocks)
    return "\n\n".join(blocks)


def _text(node) -> str:
    return " ".join(teletype.extractText(node).split())


def _table_markdown(rows: list[list[str]]) -> str | None:
    rows = [row for row in rows if any(row)]
    if not rows:
        return None
    width = max(len(row) for row in rows)
    rows = [[cell.replace("|", "\\|") for cell in row] + [""] * (width - len(row)) for row in rows]
    lines = [f"| {' | '.join(rows[0])} |", "|" + " --- |" * width]
    lines += [f"| {' | '.join(row)} |" for row in rows[1:]]
    return "\n".join(lines)


def _walk(node, blocks: list[str]) -> None:
    for child in node.childNodes:
        kind = getattr(child, "qname", None)
        if kind == _HEADING:
            level = int(child.getAttrNS(TEXTNS, "outline-level") or 1)
            if text := _text(child):
                blocks.append(f"{'#' * min(max(level, 1), 6)} {text}")
        elif kind == _PARAGRAPH:
            if text := _text(child):
                blocks.append(text)
        elif kind == _LIST:
            items = [_text(item) for item in _descendants(child, _ITEM)]
            if items := [item for item in items if item]:
                blocks.append("\n".join(f"- {item}" for item in items))
        elif kind == _TABLE:
            rows = [[_text(cell) for cell in _descendants(row, _CELL)] for row in _descendants(child, _ROW)]
            if table := _table_markdown(rows):
                blocks.append(table)
        elif getattr(child, "childNodes", None):
            _walk(child, blocks)  # sections, frames: their content counts


def _descendants(node, kind) -> list:
    """Direct items/rows/cells, not those of a nested list or table."""
    found = []
    for child in node.childNodes:
        if getattr(child, "qname", None) == kind:
            found.append(child)
        elif getattr(child, "qname", None) not in (_LIST, _TABLE):
            found.extend(_descendants(child, kind))
    return found


def _repeat(node, attribute: str) -> int:
    try:
        return min(int(node.getAttrNS(TABLENS, attribute) or 1), MAX_REPEAT)
    except ValueError:
        return 1


def _sheet_rows(table) -> list[list[str]]:
    rows: list[list[str]] = []
    for row in _descendants(table, _ROW):
        cells: list[str] = []
        for cell in row.childNodes:
            if getattr(cell, "qname", None) in (_CELL, _COVERED):
                cells += [_text(cell)] * _repeat(cell, "number-columns-repeated")
        while cells and not cells[-1]:
            cells.pop()  # the empty columns up to the sheet's end
        if cells:
            rows += [cells] * _repeat(row, "number-rows-repeated")
    return rows


def _spreadsheet(body, blocks: list[str]) -> None:
    for table in _descendants(body, _TABLE):
        if table_md := _table_markdown(_sheet_rows(table)):
            blocks.append(f"## {table.getAttrNS(TABLENS, 'name') or 'Sheet'}")
            blocks.append(table_md)


def _presentation(body, blocks: list[str]) -> None:
    for number, page in enumerate(_descendants(body, _PAGE), start=1):
        title, content, notes = "", [], []
        for child in page.childNodes:
            kind = getattr(child, "qname", None)
            if kind == _NOTES:
                _walk(child, notes)
            elif kind == _FRAME and not title and child.getAttrNS(PRESENTATIONNS, "class") == "title":
                title = _text(child)
            elif getattr(child, "childNodes", None):
                _walk(child, content)
        blocks.append(f"# {title} (slide {number})" if title else f"# Slide {number}")
        blocks += content
        if notes:
            blocks.append("### Notes:")
            blocks += notes
