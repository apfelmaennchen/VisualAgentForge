"""
Visual Agent Forge - OpenDocument Text
======================================
.odt files (LibreOffice, OpenOffice) as Markdown for the knowledge index:
headings with their level (so chunks carry their chapter), paragraphs,
lists and tables. markitdown has no converter for them; odfpy is there
anyway (pandas reads .ods spreadsheets with it).
"""

from __future__ import annotations

from pathlib import Path

from odf import teletype
from odf.namespaces import TABLENS, TEXTNS
from odf.opendocument import load

_HEADING, _PARAGRAPH, _LIST, _TABLE = (TEXTNS, "h"), (TEXTNS, "p"), (TEXTNS, "list"), (TABLENS, "table")
_ITEM, _ROW, _CELL = (TEXTNS, "list-item"), (TABLENS, "table-row"), (TABLENS, "table-cell")


def to_markdown(path: Path) -> str:
    blocks: list[str] = []
    _walk(load(str(path)).text, blocks)
    return "\n\n".join(blocks)


def _text(node) -> str:
    return " ".join(teletype.extractText(node).split())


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
            if rows := [row for row in rows if any(row)]:
                width = max(len(row) for row in rows)
                rows = [row + [""] * (width - len(row)) for row in rows]
                lines = [f"| {' | '.join(rows[0])} |", "|" + " --- |" * width]
                lines += [f"| {' | '.join(row)} |" for row in rows[1:]]
                blocks.append("\n".join(lines))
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
