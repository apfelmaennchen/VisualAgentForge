"""Web pages into the knowledge base: Wikipedia articles from its REST API
with headings, tables and infobox (no footnotes, references, images or
link URLs), other pages through trafilatura; saved as Markdown in
knowledge/web/ and indexed with their section paths. No network: the page
download is replaced."""

import asyncio
import json

import httpx
import pytest
from fastapi import FastAPI

from visual_agent_forge import cli
from visual_agent_forge.backend.api.v1.endpoints import knowledge as knowledge_endpoint
from visual_agent_forge.backend.core.project_loader import get_current_project
from visual_agent_forge.backend.services.knowledge import embeddings, web_import
from visual_agent_forge.config import settings
from visual_agent_forge.frontend.api_clients.backend_api_client.knowledge_client import KnowledgeClient

# What Wikipedia's REST API (Parsoid) returns, in short
ARTICLE = """<!DOCTYPE html><html><head><title>Apollo 11</title><style>.x{}</style></head><body>
<section data-mw-section-id="0"><table class="infobox"><tbody><tr><th colspan="2">Missionsdaten</th></tr>
<tr><th>Landeplatz Mond</th><td><a href="./Mare_Tranquillitatis">Mare Tranquillitatis</a> 0°40′26,69″N</td></tr>
</tbody></table>
<p><b>Apollo 11</b> war die fünfte bemannte <a href="./Raumfahrt" title="Raumfahrt">Raumfahrtmission</a>.<sup
class="mw-ref reference"><a href="./Apollo_11#cite_note-1"><span class="mw-reflink-text">[1]</span></a></sup>
""" + "Die Mission brachte drei Astronauten zum Mond und zurück. " * 8 + """</p></section>
<section data-mw-section-id="1"><h2 id="Erster_Ausstieg">Erster Ausstieg</h2>
<figure typeof="mw:File/Thumb"><a href="./Datei:Aldrin.jpg"><img src="//upload.wikimedia.org/a.jpg"/></a>
<figcaption>Aldrin auf dem Mond</figcaption></figure>
<p>Außerdem wurden Bodenproben entnommen und 21,6 kg Gestein gesammelt.</p></section>
<section data-mw-section-id="2"><h2 id="Einzelnachweise">Einzelnachweise</h2><div class="mw-references-wrap">
<ol class="mw-references references"><li>NASA <a href="https://nasa.gov/report">Report</a></li></ol></div></section>
<div class="navbox"><a href="./Apollo_12">Apollo 12</a></div></body></html>"""

BLOG = ("<html><head><title>Sourdough basics</title></head><body><nav><a href='/'>Home</a> Shop Login</nav>"
        "<article><h1>Sourdough basics</h1><p>" + "A starter needs flour and water every day. " * 12 + "</p>"
        "<h2>Feeding</h2><p>" + "Feed it at room temperature, twice a day. " * 12 + "</p></article>"
        "<footer>Impressum · Datenschutz</footer></body></html>")


@pytest.fixture
def pages(monkeypatch):
    """URL -> HTML the stand-in download returns (None: an error page)."""
    served: dict[str, str | None] = {}
    asked: list[str] = []

    def fake(url, project):
        asked.append(url)
        page = served.get(url)
        return page.encode("utf-8") if page else None

    # The address check stays: example hosts do not resolve, local ones are refused
    monkeypatch.setattr(web_import, "fetch_page", fake)
    served["asked"] = asked  # type: ignore[assignment]
    return served


API = "https://de.wikipedia.org/api/rest_v1/page/html/"


def test_wikipedia_urls_are_recognized():
    assert web_import.wikipedia_article("https://de.wikipedia.org/wiki/Apollo_11") == ("de", "Apollo 11")
    assert web_import.wikipedia_article("https://de.m.wikipedia.org/wiki/Apollo_11#Landung") == ("de", "Apollo 11")
    assert web_import.wikipedia_article("https://en.wikipedia.org/w/index.php?title=Pale_Blue_Dot&oldid=1") == (
        "en", "Pale Blue Dot")
    assert web_import.wikipedia_article("https://de.wikipedia.org/wiki/AC%2FDC") == ("de", "AC/DC")
    assert web_import.wikipedia_article("https://example.org/wiki/Apollo_11") is None
    assert web_import.wikipedia_article("https://de.wikipedia.org/") is None


def test_an_article_keeps_headings_and_tables_without_footnotes_images_or_urls():
    markdown = web_import.wikipedia_markdown(ARTICLE)
    assert "| Landeplatz Mond | Mare Tranquillitatis 0°40′26,69″N |" in markdown  # the infobox
    assert "## Erster Ausstieg" in markdown and "21,6 kg Gestein" in markdown
    assert "Aldrin auf dem Mond" in markdown  # an image's caption stays
    for gone in ("[1]", "http", "./", "Einzelnachweise", "Apollo 12", ".x{}", "!["):
        assert gone not in markdown, gone



def test_formulas_become_their_tex_and_videos_go():
    """MathML came out one symbol per line plus the TeX once more; a video
    left a thumbnail link."""
    html = ('<p>ein <span class="mwe-math-element"><math alttext="{\\displaystyle \\Delta v}"><mi>Δ</mi>'
            '<mi>v</mi></math><img alt="{\\displaystyle \\Delta v}" src="x.svg"></span> von 20 m/s, '
            '<math alttext="{\\displaystyle q_{tid}}"><mi>q</mi></math>.</p>'
            '<figure><a href="./Datei:x.webm"><video poster="//thumb/x.jpg"></video></a>'
            '<figcaption>Animation der Entfaltung</figcaption></figure>')
    markdown = web_import.wikipedia_markdown(html)
    assert "ein `\\Delta v` von 20 m/s, `q_{tid}`." in markdown
    assert "Animation der Entfaltung" in markdown and "thumb" not in markdown and "](" not in markdown

def test_an_article_is_loaded_from_the_api_and_saved_with_title_and_source(pages):
    pages[API + "Apollo_11"] = ARTICLE
    page = web_import.fetch("https://de.wikipedia.org/wiki/Apollo_11", None)
    assert page.wikipedia and page.title == "Apollo 11"
    text = web_import.document(page)
    assert text.startswith("# Apollo 11\n\nSource: https://de.wikipedia.org/wiki/Apollo_11 (Wikipedia, CC BY-SA 4.0")
    pages[API + "AC%2FDC"] = None
    with pytest.raises(ValueError, match="no article 'AC/DC'"):
        web_import.fetch("https://de.wikipedia.org/wiki/AC/DC", None)
    assert pages["asked"][-1] == API + "AC%2FDC"  # a slash in a title is part of it


def test_other_pages_keep_their_main_text_and_headings(pages):
    pages["https://bread.example/sourdough"] = BLOG
    page = web_import.fetch("https://bread.example/sourdough", None)
    assert not page.wikipedia and page.title == "Sourdough basics"
    assert "## Feeding" in page.markdown and "Impressum" not in page.markdown and "Login" not in page.markdown
    text = web_import.document(page)
    assert text.count("# Sourdough basics") == 1  # the page's own title heading is not doubled
    assert text.split("\n")[2].startswith("Source: https://bread.example/sourdough, retrieved ")
    pages["https://bread.example/empty"] = "<html><body><div id='app'></div></body></html>"
    with pytest.raises(ValueError, match="no readable text"):
        web_import.fetch("https://bread.example/empty", None)


def test_local_addresses_are_refused():
    with pytest.raises(PermissionError):
        web_import.fetch("http://127.0.0.1:8000/api/v1/projects", None)
    with pytest.raises(ValueError):
        web_import.fetch("file:///etc/passwd", None)


def test_file_names_are_plain():
    assert web_import.file_name("AC/DC: Live?") == "AC-DC- Live.md"
    assert web_import.file_name("...") == "page.md"
    assert len(web_import.file_name("x" * 300)) == web_import.MAX_NAME + 3


def vector(text):
    values = [0.0] * 32
    for word in text.lower().split():
        values[hash(word) % 32] += 1.0
    return values if any(values) else [1.0] + [0.0] * 31


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DIR", tmp_path)
    folder = tmp_path / "projects" / "demo"
    (folder / "knowledge").mkdir(parents=True)
    (tmp_path / "projects.json").write_text(json.dumps({"projects": {"p1": {
        "id": "p1", "name": "Demo", "slug": "demo", "path": str(folder), "api_key_hash": "x",
    }}}), encoding="utf-8")
    monkeypatch.setattr(embeddings, "embed", lambda texts, model=None, stats=None: [vector(t) for t in texts])
    return folder


def test_vaf_knowledge_add_saves_and_indexes_with_section_paths(project, pages, capsys):
    pages[API + "Apollo_11"] = ARTICLE
    assert cli.main(["knowledge", "add", "https://de.wikipedia.org/wiki/Apollo_11"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "Apollo 11: knowledge/web/Apollo 11.md" in out and "1 indexed" in out
    assert (project / "knowledge" / "web" / "Apollo 11.md").read_text(encoding="utf-8").startswith("# Apollo 11")

    from visual_agent_forge.backend.forge.tools.library.knowledge_search import with_knowledge
    from visual_agent_forge.backend.services.knowledge.knowledge_service import get_chunks_for_file

    chunks = with_knowledge(cli.resolve_project(None), lambda db: get_chunks_for_file(db, "web/Apollo 11.md"))
    paths = {c["header_path"] if isinstance(c, dict) else c.header_path for c in chunks}
    assert "Apollo 11 > Erster Ausstieg" in paths

    # The same article again is refused: one file per URL
    assert cli.main(["knowledge", "add", "https://de.wikipedia.org/wiki/Apollo_11"]) == cli.EXIT_FAILED
    assert "as knowledge/web/Apollo 11.md" in capsys.readouterr().err
    pages[API + "Nichts"] = None
    assert cli.main(["knowledge", "add", "https://de.wikipedia.org/wiki/Nichts"]) == cli.EXIT_FAILED
    assert "no article 'Nichts'" in capsys.readouterr().err


def test_the_endpoint_saves_into_the_folder_and_starts_indexing(project, pages, monkeypatch):
    pages["https://bread.example/sourdough"] = BLOG
    started = []
    monkeypatch.setattr(web_import.ingestion_tracker, "start",
                        lambda project, folder, force: started.append(folder))
    app = FastAPI()
    app.include_router(knowledge_endpoint.router, prefix="/api/v1/knowledge")
    app.dependency_overrides[get_current_project] = lambda: cli.resolve_project(None)

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as client:
            knowledge = KnowledgeClient(client, "http://t")
            return (await knowledge.add_web_page("https://bread.example/sourdough", "baking"),
                    await knowledge.add_web_page("http://192.168.1.1/admin"))

    (added, err), (refused, refusal) = asyncio.run(run())
    assert err is None and added.path == "baking/Sourdough basics.md" and added.indexing and not added.wikipedia
    assert added.characters > 500 and started == ["baking"]
    assert refused is None and "192.168.1.1" in refusal


def test_a_pdf_behind_a_page_url_is_kept_as_a_pdf(project, monkeypatch, capsys):
    """arxiv.org/pdf/2507.15917 has no '.pdf': its bytes were read as a page
    and saved as 'arxiv.org.md', 167 chunks of PDF syntax."""
    import fitz

    doc = fitz.open()
    doc.new_page().insert_text((72, 72), "Ontology engineering with large language models")
    pdf = doc.tobytes()
    served = {"https://arxiv.org/pdf/2507.15917": pdf, "https://files.example/get?id=7": b"PK\x03\x04\x00\x00zip"}
    monkeypatch.setattr(web_import, "fetch_page", lambda url, project: served.get(url))

    assert cli.main(["knowledge", "add", "https://arxiv.org/pdf/2507.15917", "--folder", "ontology"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert f"2507.15917: knowledge/ontology/2507.15917.pdf, a PDF of {len(pdf):,} bytes" in out and "1 indexed" in out
    assert (project / "knowledge" / "ontology" / "2507.15917.pdf").read_bytes() == pdf
    assert not list((project / "knowledge").rglob("*.md"))

    from visual_agent_forge.backend.forge.tools.library.knowledge_search import with_knowledge
    from visual_agent_forge.backend.services.knowledge import sources
    from visual_agent_forge.backend.services.knowledge.knowledge_service import get_chunks_for_file

    resolved = cli.resolve_project(None)
    chunks = with_knowledge(resolved, lambda db: get_chunks_for_file(db, "ontology/2507.15917.pdf"))
    text = " ".join(c["content"] if isinstance(c, dict) else c.content for c in chunks)
    assert "Ontology engineering with large language models" in text and "endobj" not in text
    assert sources.known(resolved, "https://arxiv.org/pdf/2507.15917") == "ontology/2507.15917.pdf"

    # Another binary file behind a page URL is refused, not saved as text
    with pytest.raises(ValueError, match="is a file, not a web page"):
        web_import.fetch("https://files.example/get?id=7", None)
