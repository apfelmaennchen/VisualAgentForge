"""knowledge_add: what the globe and book icons do, for an agent or a
flow; it changes the project, so a call needs approval."""

import pytest

from tool_helpers import run_tool, workbench  # noqa: F401
from visual_agent_forge.backend.forge.tools.library import knowledge_add as tool
from visual_agent_forge.backend.services.knowledge import web_import
from visual_agent_forge.backend.services.knowledge.web_import import WebPage


@pytest.fixture
def indexing(monkeypatch):
    started = []
    monkeypatch.setattr(web_import.ingestion_tracker, "start", lambda project, folder, force: started.append(folder))
    return started


def test_a_web_page_goes_into_web(workbench, indexing, monkeypatch):  # noqa: F811
    monkeypatch.setattr(web_import, "fetch", lambda url, project: WebPage(url, "Sourdough basics", "# Sourdough\n\nFlour."))
    text = run_tool(tool.knowledge_add, workbench.project, source="https://bread.example/sourdough")
    assert "Saved 'Sourdough basics' as knowledge/web/Sourdough basics.md" in text and "background" in text
    assert (workbench.project.knowledge_dir / "web" / "Sourdough basics.md").is_file() and indexing == ["web"]
    data = run_tool(tool.knowledge_add, workbench.project, json_output=True, source="https://bread.example/rye",
                    folder="baking").data
    assert data == {"path": "baking/Sourdough basics.md", "title": "Sourdough basics", "replaced": False,
                    "beside": None, "indexing": True}


def test_a_work_file_and_a_file_behind_a_url(workbench, indexing, monkeypatch):  # noqa: F811
    (workbench.root / "s1" / "child" / "vertrag.pdf").write_bytes(b"%PDF-1.4 x")
    data = run_tool(tool.knowledge_add, workbench.project, json_output=True, source="vertrag.pdf",
                    folder="contracts").data
    assert data["path"] == "contracts/vertrag.pdf" and data["title"] is None
    assert (workbench.project.knowledge_dir / "contracts" / "vertrag.pdf").is_file()

    def fake_download(project, session_id, url, _json_output):
        (workbench.root / "s1" / "child" / "buch.epub").write_bytes(b"epub")
        return {"files": ["buch.epub"]}

    monkeypatch.setattr(tool, "download_file", fake_download)
    data = run_tool(tool.knowledge_add, workbench.project, json_output=True,
                    source="https://books.example/buch.epub").data
    assert data["path"] == "buch.epub" and (workbench.project.knowledge_dir / "buch.epub").is_file()


def test_what_it_refuses_and_that_it_asks(workbench, indexing):  # noqa: F811
    (workbench.root / "s1" / "child" / "notes.zip").write_bytes(b"zip")
    assert "would not be searchable" in run_tool(tool.knowledge_add, workbench.project, source="notes.zip")
    assert "not found" in run_tool(tool.knowledge_add, workbench.project, source="nothing.pdf")
    # Only work files, through the path rules: nothing from outside the workbench
    (workbench.root.parent / "secret.pdf").write_bytes(b"%PDF")
    assert "not found" in run_tool(tool.knowledge_add, workbench.project, source="../secret.pdf")
    refused = run_tool(tool.knowledge_add, workbench.project, source="notes.zip",
                       approve=lambda name, args, reason=None: __import__(
                           "visual_agent_forge.backend.services.approval_service", fromlist=["ApprovalDecision"]
                       ).ApprovalDecision(approved=False, status="denied"))
    assert "rejected this call" in refused
    assert tool.knowledge_add.requires_approval is True and indexing == []


def test_the_url_stays_with_the_file(workbench, indexing, monkeypatch):  # noqa: F811
    """A downloaded paper has no other trace of its link: the index keeps
    where each file came from, shows it in the file list and the chunks; an
    upload in its place or deleting the file ends it."""
    from visual_agent_forge.backend.core.database import get_session_by_path
    from visual_agent_forge.backend.services.knowledge import knowledge_status, sources

    project = workbench.project
    monkeypatch.setattr(web_import, "fetch", lambda url, project: WebPage(url, "Sourdough basics", "# Sourdough\n\nFlour."))
    run_tool(tool.knowledge_add, project, source="https://bread.example/sourdough")

    def fake_download(project, session_id, url, _json_output):
        (workbench.root / "s1" / "child" / "1201.4089v3.pdf").write_bytes(b"%PDF-1.4 x")
        return {"files": ["1201.4089v3.pdf"]}

    monkeypatch.setattr(tool, "download_file", fake_download)
    run_tool(tool.knowledge_add, project, source="https://arxiv.org/pdf/1201.4089v3.pdf", folder="ontology")

    def urls():
        db = get_session_by_path(project.db_path)
        try:
            return sources.of(db)
        finally:
            db.close()

    assert urls() == {"web/Sourdough basics.md": "https://bread.example/sourdough",
                      "ontology/1201.4089v3.pdf": "https://arxiv.org/pdf/1201.4089v3.pdf"}
    listed = {f.path: f.source for f in knowledge_status.all_file_statuses(project)}
    assert listed["ontology/1201.4089v3.pdf"] == "https://arxiv.org/pdf/1201.4089v3.pdf"
    assert knowledge_status.file_chunks(project, "web/Sourdough basics.md").source == "https://bread.example/sourdough"

    # An upload of that name does not take the page's place (nor its URL)
    own = knowledge_status.save_uploads(project, "web", [("Sourdough basics.md", b"# My own notes\n")])
    assert own.saved == ["web/Sourdough basics 2.md"] and own.beside == ["web/Sourdough basics.md"]
    knowledge_status.delete_file(project, "ontology/1201.4089v3.pdf")
    knowledge_status.delete_file(project, "web/Sourdough basics.md")
    assert urls() == {}


def test_a_url_taken_before_is_refused(workbench, indexing, monkeypatch):  # noqa: F811
    """One file per URL: a second copy made every search hit it twice. The
    same page under another spelling (a trailing slash, a #fragment) or
    after a redirect counts; deleting the file frees the URL again."""
    from visual_agent_forge.backend.services.knowledge import knowledge_status

    project = workbench.project
    redirects = {"https://bread.example/old-sourdough": "https://bread.example/sourdough"}
    monkeypatch.setattr(web_import, "fetch", lambda url, project: WebPage(
        redirects.get(url, url), "Sourdough basics", "# Sourdough\n\nFlour."))
    run_tool(tool.knowledge_add, project, source="https://bread.example/sourdough")
    for again in ("https://bread.example/sourdough/", "https://bread.example/sourdough#starter",
                  "https://bread.example/old-sourdough"):
        refused = run_tool(tool.knowledge_add, project, source=again, folder="baking")
        assert refused.is_error and "as knowledge/web/Sourdough basics.md" in str(refused)
        assert "delete that file first" in str(refused)
    assert not (project.knowledge_dir / "baking").exists()

    downloads = []

    def fake_download(project, session_id, url, _json_output):
        downloads.append(url)
        (workbench.root / "s1" / "child" / "paper.pdf").write_bytes(b"%PDF-1.4 x")
        return {"files": ["paper.pdf"]}

    monkeypatch.setattr(tool, "download_file", fake_download)
    run_tool(tool.knowledge_add, project, source="https://arxiv.org/pdf/1201.4089v3.pdf", folder="papers")
    refused = run_tool(tool.knowledge_add, project, source="https://arxiv.org/pdf/1201.4089v3.pdf")
    assert refused.is_error and "knowledge/papers/paper.pdf" in str(refused) and len(downloads) == 1

    knowledge_status.delete_file(project, "web/Sourdough basics.md")
    assert not run_tool(tool.knowledge_add, project, source="https://bread.example/sourdough").is_error


def test_a_file_of_the_same_name_from_another_source_stays(workbench, indexing, monkeypatch):  # noqa: F811
    """Publishers call many PDFs 'article.pdf': the second replaced the
    first with its index and URL, unseen in a flow. Now both stay."""
    from visual_agent_forge.backend.services.knowledge import knowledge_status, sources

    project = workbench.project

    def download(project_, session_id, url, _json_output):
        body = f"PDF from {url}".encode()
        (workbench.root / "s1" / "child").mkdir(parents=True, exist_ok=True)
        (workbench.root / "s1" / "child" / "article.pdf").write_bytes(body)
        return {"files": ["article.pdf"]}
    monkeypatch.setattr(tool, "download_file", download)
    first = run_tool(tool.knowledge_add, project, json_output=True, source="https://www.journal-a.org/1/article.pdf",
                     folder="papers").data
    second = run_tool(tool.knowledge_add, project, json_output=True, source="https://arxiv.org/pdf/x/article.pdf",
                      folder="papers").data
    third = run_tool(tool.knowledge_add, project, json_output=True, source="https://arxiv.org/pdf/y/article.pdf",
                     folder="papers").data
    assert first["path"] == "papers/article.pdf" and first["beside"] is None
    assert second == {**second, "path": "papers/article (arxiv.org).pdf", "beside": "papers/article.pdf",
                      "replaced": False}
    assert third["path"] == "papers/article (arxiv.org) 2.pdf"
    base = project.knowledge_dir / "papers"
    assert (base / "article.pdf").read_bytes() == b"PDF from https://www.journal-a.org/1/article.pdf"
    assert sources.known(project, "https://www.journal-a.org/1/article.pdf") == "papers/article.pdf"
    assert sources.known(project, "https://arxiv.org/pdf/x/article.pdf") == "papers/article (arxiv.org).pdf"
    text = run_tool(tool.knowledge_add, project, source="https://other.org/article.pdf", folder="papers")
    assert "(knowledge/papers/article.pdf, of that name from another source, stays)" in str(text)

    # Uploads in Knowledge › Files: over a file without a URL a new version
    # replaces it; over one with a URL both stay; a placeholder's file
    # (source_url) beside another source's file stays apart as well
    (base / "notes.md").write_text("old", encoding="utf-8")
    assert knowledge_status.save_uploads(project, "papers", [("notes.md", b"new")]).replaced == ["papers/notes.md"]
    plain = knowledge_status.save_uploads(project, "papers", [("article.pdf", b"mine")])
    assert plain.saved == ["papers/article 2.pdf"] and plain.beside == ["papers/article.pdf"]
    same = knowledge_status.save_uploads(project, "papers", [("article.pdf", b"again")],
                                         url="https://www.journal-a.org/1/article.pdf#page=2")
    assert same.saved == same.replaced == ["papers/article.pdf"]  # the same source: a new version of it
