"""
Visual Agent Forge - Markdown Cleanup for the Index
===================================================
Converted documents carry much the search should not see; left in, it
dilutes the vectors, fills the full-text index with URL words and makes
chunks that match every question. Measured on a Wikipedia article printed
to PDF: 29 % of the text were link URLs, the browser's header and footer
lines became chunks that ranked above the answer, and all 67 chunks had
the same section because the article's headings were bold text.

For every format but plain text (PDF, Office, OpenDocument, HTML, e-books
and Markdown files, whose web pages saved as Markdown were full of URLs):
- links become their text: `[Mondlandung](https://…)` → `Mondlandung`;
  images their description: `![Crew of Apollo 11](https://…)` → `Crew of
  Apollo 11`. A URL is no word anyone searches for, and it only blurs the
  vector of the text around it;
- footnote marks go (`<sup>[25]</sup>`, `[[25]](https://…#cite_note-25)`),
  other superscripts keep their text (m<sup>2</sup> → m2); underline and
  strike markup goes.

For PDFs also (clean_pdf, page by page):
- running headers and footers go: a line among the first or last lines of
  at least half of the pages (date, URL, "page 3/10"; digits count as
  equal). Lines inside the pages are never taken for them;
- a line that is only bold text (a heading set in bold, not in a larger
  font) becomes a heading one level below the last real one;
- headings lose their bold markup, so section names read "Rückflug".

The file itself never changes: the index holds the cleaned text, and
whoever needs a URL reads the file.
"""

from __future__ import annotations

import re
from collections import Counter

# Raised when the cleanup or the chunker changes what goes into the index:
# files indexed with an older one are indexed again by the next update
# (ingestor.chunking). 2: Markdown files cleaned too, links with a title,
# images, footnote links. 3: pieces of a block too large for one chunk fill
# chunks with the blocks around them
VERSION = 3

# Footnote marks in brackets: [25], [25][26], [a] (links inside are already
# plain text); a bare number stays, it may be an exponent (m<sup>2</sup>)
_FOOTNOTE_SUP = re.compile(r"<sup>\s*(?:\[\s*[\w,–-]{1,6}\s*\]\s*)+</sup>", re.IGNORECASE)
_SUP = re.compile(r"</?sup>", re.IGNORECASE)
_UNDERLINE = re.compile(r"</?u>", re.IGNORECASE)
_STRIKE = re.compile(r"~~")
# [text](target "title"), not images; the target may hold one level of
# parentheses (…_(Optik)), the title is optional (HTML conversions and web
# clippings write one: [Hydrazin](https://… "Hydrazin"))
_LINK = re.compile(r'(?<!!)\[([^\]]*)\]\((?:[^()\s]|\([^()]*\))*(?:\s+"[^"]*")?\)')
_TARGET = r'\((?:[^()\s]|\([^()]*\))*(?:\s+"[^"]*")?\)'
_IMAGE = re.compile(r"!\[([^\]]*)\]" + _TARGET)
# A footnote mark as a link (web pages saved as Markdown): [[25]](…#cite_note-25)
_FOOTNOTE_LINK = re.compile(r"\[\[\s*[\w,–-]{1,6}\s*\]\]" + _TARGET)
_BOLD_LINE = re.compile(r"\*\*([^*\n]{3,80})\*\*")
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_DIGITS = re.compile(r"\d+")

# Where running headers and footers stand: the first and last lines of a page
EDGE_LINES = 2
MAX_RUNNING_LENGTH = 150


def clean(markdown: str) -> str:
    text = _UNDERLINE.sub("", markdown)
    text = _STRIKE.sub("", text)
    text = _FOOTNOTE_LINK.sub("", text)
    # Images first: a linked image ([![Foto](bild)](seite)) is a link then
    text = _IMAGE.sub(lambda m: m.group(1), text)
    text = _unlink(text)
    text = _FOOTNOTE_SUP.sub("", text)
    text = _SUP.sub("", text)
    text = "\n".join(_plain_heading(line) for line in text.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def clean_pdf(pages: list[str]) -> str:
    """A PDF's pages (Markdown each) as one cleaned document."""
    running = _running_lines(pages)
    kept = [
        "\n".join(line for line in page.split("\n") if not (_candidate(line) and _key(line) in running))
        for page in pages
    ]
    return clean("\n".join(_bold_lines_as_headings("\n\n".join(kept).split("\n"))))


def _unlink(text: str) -> str:
    # Nested brackets in link texts are rare; a second pass catches links
    # that contained a link
    for _ in range(2):
        text = _LINK.sub(_link_text, text)
    return text


def unlink(text: str) -> str:
    """Links as their text, nothing else changed (the eval compares with it)."""
    return _unlink(text)


def _link_text(match: re.Match[str]) -> str:
    # Two links back to back lost the space between them in the conversion
    # ([catadioptric](…)[cassegrain](…)): without it the words would merge
    follows = match.string[match.end():match.end() + 1]
    return match.group(1) + (" " if follows == "[" else "")


def _key(line: str) -> str:
    return _DIGITS.sub("#", line.strip())


def _candidate(line: str) -> bool:
    stripped = line.strip()
    return bool(stripped) and len(stripped) <= MAX_RUNNING_LENGTH and not stripped.startswith(("|", "#"))


def _running_lines(pages: list[str]) -> set[str]:
    """Keys of lines at the edges of at least half the pages (two at least)."""
    counts: Counter[str] = Counter()
    for page in pages:
        lines = [line for line in page.split("\n") if line.strip()]
        edges = lines[:EDGE_LINES] + lines[-EDGE_LINES:]
        counts.update({_key(line) for line in edges if _candidate(line)})
    needed = max(2, (len(pages) + 1) // 2)
    return {key for key, count in counts.items() if count >= needed}


def _is_heading_text(text: str) -> bool:
    """Bold text that reads like a heading: words, not a number, a time or
    an abbreviation (bold table cells), not a sentence."""
    text = text.strip()
    letters = sum(ch.isalpha() for ch in text)
    return letters >= 4 and letters >= len(text) / 2 and not text.endswith((".", ":", ",", ";"))


def _bold_lines_as_headings(lines: list[str]) -> list[str]:
    level = 1  # of the last real heading; bold headings go one below it
    out = []
    for line in lines:
        if heading := _HEADING.match(line):
            level = len(heading.group(1))
        elif (bold := _BOLD_LINE.fullmatch(line.strip())) and _is_heading_text(bold.group(1)):
            line = f"{'#' * min(level + 1, 6)} {bold.group(1).strip()}"
        out.append(line)
    return out


def _plain_heading(line: str) -> str:
    heading = _HEADING.match(line)
    if not heading:
        return line
    return f"{heading.group(1)} {heading.group(2).replace('**', '').replace('__', '').strip()}"
