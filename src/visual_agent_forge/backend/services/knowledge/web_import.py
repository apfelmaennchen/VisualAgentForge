"""
Visual Agent Forge - Web Pages into the Knowledge Base
======================================================
Loads a web page and keeps it as a Markdown file in knowledge/ (by default
knowledge/web/), with its headings: the chunker gives every chunk its
section path ("Apollo 11 > Erster Ausstieg"), which pages saved with a
reader service had lost (cut by length alone, a fact opened a chunk about
something else).

- Wikipedia: the article's HTML from Wikipedia's REST API (/api/rest_v1/
  page/html/<title>), converted like an HTML document. Not the plain-text
  extract: that keeps headings but drops tables and the infobox, where an
  article's key data stand (Apollo 11: launch, landing site, crew).
  Footnote marks, the references list, navigation boxes and images go;
  links become their text (Wikipedia's are relative, useless outside it).
- Any other page: its main text without menus and footers (trafilatura,
  as scrape_website reads pages), with headings and tables.

The file starts with the title and a source line (URL, date, for
Wikipedia the license). Requests go through http_utils: public hosts only
(redirects included), size-limited.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass
from datetime import date

import trafilatura
from bs4 import BeautifulSoup
from markitdown.converters import HtmlConverter

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.forge.tools.http_utils import validate_public_url
from visual_agent_forge.backend.forge.tools.library.trafilatura_tool import fetch_page, is_pdf
from visual_agent_forge.backend.forge.tools.path_resolver import safe_filename
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.backend.services.knowledge import sources
from visual_agent_forge.backend.services.knowledge.knowledge_status import (
    create_folder,
    ingestion_tracker,
    resolve_folder,
    save_uploads,
)
from visual_agent_forge.schemas.knowledge import WEB_FOLDER, UploadResult

WIKIPEDIA_LICENSE = "CC BY-SA 4.0"
# de.wikipedia.org, de.m.wikipedia.org
_WIKIPEDIA_HOST = re.compile(r"^(?P<lang>[a-z][a-z0-9-]*)\.(?:m\.)?wikipedia\.org$")
# What a Wikipedia article holds besides its text: footnote marks and the
# references list, navigation boxes, maintenance notes, images
_WIKIPEDIA_NOISE = (
    "style", "script", "link", "meta", "img", "video", "audio",
    "sup.reference", "sup.mw-ref", ".mw-references-wrap", ".reflist", "ol.references",
    ".navbox", ".navigation-not-searchable", ".noprint", ".metadata", ".mw-editsection",
    ".sistersitebox", ".ambox",
)
_UNSAFE_NAME = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')
MAX_NAME = 120


@dataclass
class WebPage:
    url: str
    title: str
    markdown: str
    wikipedia: bool = False
    # A PDF behind a URL without '.pdf' (arxiv.org/pdf/2507.15917): kept
    # as the PDF it is, read by the index like any upload
    pdf: bytes | None = None


def wikipedia_article(url: str) -> tuple[str, str] | None:
    """(language, title) of a Wikipedia article URL, else None:
    /wiki/Apollo_11 and /w/index.php?title=Apollo_11, mobile pages too."""
    parsed = urllib.parse.urlsplit(url.strip())
    match = _WIKIPEDIA_HOST.match((parsed.hostname or "").lower())
    if not match:
        return None
    title = ""
    if parsed.path.startswith("/wiki/"):
        title = parsed.path[len("/wiki/"):]
    elif parsed.path.startswith("/w/index.php"):
        title = urllib.parse.parse_qs(parsed.query).get("title", [""])[0]
    title = urllib.parse.unquote(title).replace("_", " ").strip()
    return (match.group("lang"), title) if title else None


def wikipedia_markdown(html: str) -> str:
    """The article's HTML (REST API, Parsoid) as Markdown: text, headings,
    tables; without footnotes, references, navigation boxes and images,
    links as their text."""
    soup = BeautifulSoup(html, "html.parser")
    _formulas_as_tex(soup)
    for selector in _WIKIPEDIA_NOISE:
        for element in soup.select(selector):
            element.decompose()
    for link in soup.find_all("a"):
        link.unwrap()
    markdown = HtmlConverter().convert_string(str(soup)).markdown
    return without_empty_sections(re.sub(r"\n{3,}", "\n\n", markdown).strip())


def _formulas_as_tex(soup: BeautifulSoup) -> None:
    """A formula as its TeX (`\\Delta v`): its MathML came out as one
    symbol per line, followed by the TeX once more."""
    for element in soup.select(".mwe-math-element") + soup.find_all("math"):
        if element.decomposed:  # a <math> inside a wrapper already replaced
            continue
        math = element if element.name == "math" else element.find("math")
        fallback = element.find("img")
        tex = (math.get("alttext") if math else None) or (fallback.get("alt") if fallback else None) or ""
        tex = re.sub(r"^\{\\displaystyle\s*(.*)\}$", r"\1", tex.strip(), flags=re.S).strip()
        code = soup.new_tag("code")  # as code: Markdown would escape its underscores
        code.string = tex
        element.replace_with(code if tex else "")


def without_empty_sections(markdown: str) -> str:
    """Headings with nothing under them go ("Einzelnachweise" once its list
    is gone): a heading followed by one of the same or a higher level, or by
    the end."""
    lines = markdown.split("\n")
    kept: list[str] = []
    for i, line in enumerate(lines):
        level = _heading_level(line)
        if level:
            following = next((later for later in lines[i + 1:] if later.strip()), None)
            next_level = _heading_level(following) if following is not None else 1
            if next_level and next_level <= level:
                continue
        kept.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()


def _heading_level(line: str) -> int:
    match = re.match(r"(#{1,6})\s", line)
    return len(match.group(1)) if match else 0


def page_markdown(html: bytes, url: str) -> tuple[str, str]:
    """(title, Markdown) of any page: its main text with headings and
    tables, without menus, footers and link URLs."""
    text = trafilatura.extract(html, output_format="markdown", url=url, include_links=False,
                               include_tables=True, include_formatting=True) or ""
    metadata = trafilatura.extract_metadata(html, default_url=url)
    title = (metadata.title if metadata else None) or urllib.parse.urlsplit(url).netloc
    return title.strip(), text.strip()


def fetch(url: str, project: ProjectContext | None) -> WebPage:
    """Raises ValueError (bad URL, nothing to read) or PermissionError (a
    local address)."""
    url = url.strip()
    validate_public_url(url, project)
    article = wikipedia_article(url)
    if article:
        lang, title = article
        api = (f"https://{lang}.wikipedia.org/api/rest_v1/page/html/"
               f"{urllib.parse.quote(title.replace(' ', '_'), safe='')}")
        html = fetch_page(api, project)
        if not html:
            raise ValueError(f"Wikipedia ({lang}) has no article '{title}'.")
        text = html.decode("utf-8", errors="replace")
        heading = BeautifulSoup(text, "html.parser").title
        # Parsoid's <title> has the article's own spelling (the URL may be lower case)
        if heading and heading.get_text(strip=True):
            title = heading.get_text(strip=True).replace("_", " ")
        page = WebPage(url=f"https://{lang}.wikipedia.org/wiki/{urllib.parse.quote(title.replace(' ', '_'))}",
                       title=title, markdown=wikipedia_markdown(text), wikipedia=True)
    else:
        html = fetch_page(url, project)
        if not html:
            raise ValueError(f"Could not load '{url}' (unreachable, blocked or not HTML).")
        # Its bytes were read as a page: 167 chunks of PDF syntax, embedded
        # and searchable, the bibliography found no title
        if is_pdf(html):
            stem = safe_filename(urllib.parse.unquote(urllib.parse.urlsplit(url).path.rstrip("/")), "document")
            stem = stem[:-4] if stem.lower().endswith(".pdf") else stem
            return WebPage(url=url, title=stem, markdown="", pdf=html)
        if b"\x00" in html[:4096]:
            raise ValueError(f"'{url}' is a file, not a web page; upload it in Knowledge › Files "
                             "(or give a link ending in its file type, e.g. .docx).")
        title, markdown = page_markdown(html, url)
        page = WebPage(url=url, title=title, markdown=markdown)
    if len(page.markdown) < 200:
        raise ValueError(f"'{url}' has no readable text (a page built by JavaScript, or a login page?).")
    return page


def document(page: WebPage, today: date | None = None) -> str:
    """The file: the title as the top heading (so it heads every chunk's
    path), a source line, the page."""
    source = f"Source: {page.url}"
    if page.wikipedia:
        source += f" (Wikipedia, {WIKIPEDIA_LICENSE}; the authors are in the article's history)"
    source += f", retrieved {(today or date.today()).isoformat()}"
    body = page.markdown
    starts_with_title = re.match(r"#\s+(.+)", body)
    if starts_with_title and starts_with_title.group(1).strip() == page.title:
        head, _, body = body.partition("\n")
        return f"{head}\n\n{source}\n\n{body.strip()}\n"
    return f"# {page.title}\n\n{source}\n\n{body}\n"


def file_name(title: str) -> str:
    name = _UNSAFE_NAME.sub("-", title).strip(" .-")[:MAX_NAME].strip(" .-")
    return f"{name or 'page'}.md"


def add(project: ProjectContext, url: str, folder: str = WEB_FOLDER,
        index: bool = True) -> tuple[WebPage, UploadResult, bool]:
    """Loads the page (a PDF behind the URL is kept as a PDF), saves it into `folder` of knowledge/ (a page of the
    same title from another URL stays, this one gets a free name) and
    starts an index update of that folder in
    the background. (page, saved, whether indexing started; False: a run
    is going on, the folder is indexed right after it.)"""
    sources.refuse_known(project, url)
    page = fetch(url, project)
    if page.url != url:
        sources.refuse_known(project, page.url)  # redirected to a page taken before
    if folder and not resolve_folder(project, None)[0].joinpath(folder.strip("/")).is_dir():
        create_folder(project, folder)  # web/ the first time; checks the name
    if page.pdf is not None:
        saved = [(f"{page.title}.pdf", page.pdf)]
    else:
        saved = [(file_name(page.title), document(page).encode("utf-8"))]
    result = save_uploads(project, folder, saved, url=page.url)
    sources.remember(project, result.saved[0], page.url)
    logger.info(f"Knowledge: {'PDF' if page.pdf is not None else 'web page'} {page.url} saved as "
                f"{result.saved[0]} ({project.slug}).")
    if not index:
        return page, result, False
    return page, result, ingestion_tracker.start_or_queue(project, folder)

