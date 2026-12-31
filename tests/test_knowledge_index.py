"""Knowledge index: incremental indexing with a per-file record, removal of
deleted files, failures, the status of every file and the endpoints of the
Knowledge view. No Ollama and no tokenizer download: chunker and embeddings
are replaced."""

import asyncio
import os
import time

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text

from flow_helpers import make_project
from visual_agent_forge.backend.api.v1.endpoints import files as files_endpoint
from visual_agent_forge.backend.api.v1.endpoints import knowledge as knowledge_endpoint
from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.core.project_loader import get_current_project
from visual_agent_forge.backend.models.knowledge import ChunkModel, KnowledgeFile
from visual_agent_forge.backend.services.knowledge import ingestor as ingestor_module
from visual_agent_forge.backend.services.knowledge import embeddings
from visual_agent_forge.backend.services.knowledge.knowledge_status import (
    KnowledgePathError,
    file_statuses,
    resolve_folder,
    save_uploads,
)
from visual_agent_forge.config import settings
from visual_agent_forge.frontend.components import knowledge_ui as view
from visual_agent_forge.schemas.knowledge import (
    FileChunks,
    FolderInfo,
    IngestionState,
    KnowledgeStatus,
    SearchHit,
)

DIM = 2560  # as qwen3-embedding:4b


def one_hot(index: int) -> list[float]:
    vector = [0.0] * DIM
    vector[index % DIM] = 1.0
    return vector


class ParagraphChunker:
    """One chunk per paragraph instead of the tokenizer-based chunker."""

    def __init__(self, **kwargs):
        pass

    def chunk_markdown(self, markdown: str):
        return [{"content": p.strip(), "header_path": "Intro"} for p in markdown.split("\n\n") if p.strip()]


def fake_embed(texts: list[str], model: str | None = None, stats=None) -> list[list[float]]:
    if any("boom" in t for t in texts):
        raise RuntimeError("embeddings model not found")
    return [one_hot(len(t)) for t in texts]


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(ingestor_module, "MarkdownChunker", ParagraphChunker)
    monkeypatch.setattr(embeddings, "embed", fake_embed)
    monkeypatch.setattr(embeddings, "embed_one", lambda q, model=None: one_hot(20))
    project = make_project(tmp_path)
    files = {
        "a.md": "# A\n\nPayment terms are 30 days.\n\nLate fees apply.",
        "contracts/b.txt": "Contract with Miller.\n\nValid until 2027.",
        "contracts/logo.png": "not an image",
        ".hidden/secret.md": "hidden",
    }
    for name, content in files.items():
        path = tmp_path / "knowledge" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    return project


def ingest(project, folder=None, force=False):
    db = get_session_by_path(project.db_path)
    try:
        return ingestor_module.KnowledgeIngestor(db).ingest_directory(project.knowledge_dir, folder, force=force)
    finally:
        db.close()


def index_rows(project, path):
    db = get_session_by_path(project.db_path)
    try:
        conn = db.connection()
        return (
            db.query(ChunkModel).filter(ChunkModel.file_path == path).count(),
            conn.execute(text("SELECT count(*) FROM chunks_tri WHERE file_path = :p"), {"p": path}).scalar(),
            conn.execute(text("SELECT count(*) FROM vec_chunks WHERE file_path = :p"), {"p": path}).scalar(),
        )
    finally:
        db.close()


def touch(path, content):
    path.write_text(content)
    stamp = time.time() + 5  # a clearly different modification time
    os.utime(path, (stamp, stamp))


def test_only_new_and_changed_files_are_indexed(project):
    first = ingest(project)
    assert (first.total, first.indexed, first.skipped, first.errors) == (2, 2, 0, [])
    assert index_rows(project, "a.md") == (3, 3, 3)

    again = ingest(project)
    assert (again.indexed, again.skipped) == (0, 2)

    touch(project.knowledge_dir / "a.md", "Only one paragraph now.")
    changed = ingest(project)
    assert (changed.indexed, changed.skipped) == (1, 1)
    assert index_rows(project, "a.md") == (1, 1, 1)  # old chunks replaced

    assert ingest(project, force=True).indexed == 2


def test_deleted_files_leave_the_index(project):
    ingest(project)
    (project.knowledge_dir / "contracts" / "b.txt").unlink()
    result = ingest(project)
    assert result.removed == 1
    assert index_rows(project, "contracts/b.txt") == (0, 0, 0)
    db = get_session_by_path(project.db_path)
    assert db.get(KnowledgeFile, "contracts/b.txt") is None
    db.close()


def test_a_sub_folder_run_leaves_other_folders_alone(project):
    ingest(project)
    (project.knowledge_dir / "a.md").unlink()
    result = ingest(project, "contracts")
    assert (result.total, result.removed) == (1, 0)
    assert index_rows(project, "a.md")[0] == 3


def test_failures_are_recorded_and_keep_the_old_chunks(project):
    ingest(project)
    touch(project.knowledge_dir / "a.md", "This will go boom.")
    (project.knowledge_dir / "empty.md").write_text("   ")
    result = ingest(project)
    assert sorted(result.errors) == ["a.md: embeddings model not found", "empty.md: No text found in the file."]
    assert index_rows(project, "a.md")[0] == 3  # rolled back, the old chunks stay

    files, counts = file_statuses(project)
    by_path = {f.path: f for f in files}
    assert by_path["a.md"].status == "failed" and by_path["a.md"].error == "embeddings model not found"
    assert counts.failed == 2
    # A failed file is retried on the next run
    touch(project.knowledge_dir / "a.md", "Fixed.")
    assert ingest(project).indexed == 1


def test_status_of_every_file(project):
    ingest(project)
    touch(project.knowledge_dir / "contracts" / "b.txt", "Changed.")
    (project.knowledge_dir / "new.md").write_text("New file.")
    (project.knowledge_dir / "a.md").unlink()
    # Indexed before VAF kept records: chunks without a KnowledgeFile row
    (project.knowledge_dir / "legacy.md").write_text("Old.")
    db = get_session_by_path(project.db_path)
    db.add(ChunkModel(file_path="legacy.md", chunk_index=0, content="Old."))
    db.commit()
    db.close()

    files, counts = file_statuses(project)
    assert {f.path: f.status for f in files} == {
        "a.md": "missing",
        "contracts/b.txt": "changed",
        "contracts/logo.png": "unsupported",
        "legacy.md": "indexed",
        "new.md": "not_indexed",
    }
    assert (counts.files, counts.indexed, counts.missing, counts.chunks) == (5, 1, 1, 3 + 2 + 1)
    in_contracts, _ = file_statuses(project, "contracts")
    assert [f.path for f in in_contracts] == ["contracts/b.txt", "contracts/logo.png"]


def link(target, path):
    try:
        os.symlink(target, path)
    except (OSError, NotImplementedError):
        pytest.skip("symbolic links need rights this system does not give")


def test_a_link_to_a_file_outside_is_not_indexed(project, tmp_path):
    private = tmp_path / "private" / "notes.md"
    private.parent.mkdir()
    private.write_text("Private notes: the bank PIN.")
    # Indexed while it was a file of its own, then replaced by a link
    (project.knowledge_dir / "notes.md").write_text("Meeting notes.")
    assert ingest(project).indexed == 3
    (project.knowledge_dir / "notes.md").unlink()
    link(private, project.knowledge_dir / "notes.md")
    # A link that stays inside knowledge/ is fine
    link(project.knowledge_dir / "a.md", project.knowledge_dir / "contracts" / "same_as_a.md")

    result = ingest(project)
    assert result.removed == 1 and index_rows(project, "notes.md") == (0, 0, 0)
    assert index_rows(project, "contracts/same_as_a.md")[0] == 3
    statuses = {f.path: f.status for f in file_statuses(project)[0]}
    assert statuses["notes.md"] == "outside" and statuses["contracts/same_as_a.md"] == "indexed"
    assert file_statuses(project)[1].outside == 1


@pytest.mark.parametrize("folder", ["../outside", "contracts/../../x", "nope"])
def test_folders_stay_inside_the_knowledge_folder(project, folder):
    with pytest.raises(KnowledgePathError):
        resolve_folder(project, folder)


def test_folder_forms(project):
    assert resolve_folder(project, "knowledge/contracts/")[1] == "contracts"
    assert resolve_folder(project, "")[1] == ""


# --- endpoints ----------------------------------------------------------------


@pytest.fixture
def app(project):
    app = FastAPI()
    app.include_router(knowledge_endpoint.router, prefix="/api/v1/knowledge")
    app.include_router(files_endpoint.router, prefix="/api/v1/files")
    app.dependency_overrides[get_current_project] = lambda: project
    return app


def call(app, method, url, **kwargs):
    async def run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            response = await client.request(method, url, **kwargs)
            if method == "POST" and url.endswith("/index") and response.status_code == 202:
                for _ in range(100):  # the run is a worker thread of this loop
                    state = (await client.get(url)).json()
                    if not state["running"]:
                        return response, state
                    await asyncio.sleep(0.05)
            return response, None
    return asyncio.run(run())


def test_index_status_chunks_and_search_endpoints(app, project):
    res, final = call(app, "POST", "/api/v1/knowledge/index", json={"folder": "", "force": False})
    assert res.status_code == 202 and IngestionState.model_validate(res.json()).running
    final = IngestionState.model_validate(final)
    assert (final.total, final.done, final.indexed, final.running) == (2, 2, 2, False)
    assert final.finished_at is not None

    res, _ = call(app, "GET", "/api/v1/knowledge/status", params={"folder": "contracts"})
    status = KnowledgeStatus.model_validate(res.json())
    assert status.folder == "contracts" and status.folders == ["contracts"]
    assert [(f.path, f.status, f.chunks) for f in status.files] == [
        ("contracts/b.txt", "indexed", 2), ("contracts/logo.png", "unsupported", 0)]
    assert status.ingestion.indexed == 2

    res, _ = call(app, "GET", "/api/v1/knowledge/chunks", params={"path": "a.md"})
    chunks = FileChunks.model_validate(res.json())
    assert [c.chunk_index for c in chunks.chunks] == [0, 1, 2] and chunks.chunks[1].content == "Payment terms are 30 days."

    res, _ = call(app, "POST", "/api/v1/knowledge/search", json={"query": "payment terms", "limit": 3})
    hits = [SearchHit.model_validate(h) for h in res.json()]
    top = next(h for h in hits if h.content == "Payment terms are 30 days.")
    assert top.rank_fts == 1 and top.rank_vec is not None and top.chunk_index == 1


def test_endpoint_errors(app):
    assert call(app, "GET", "/api/v1/knowledge/status", params={"folder": "../x"})[0].status_code == 404
    assert call(app, "POST", "/api/v1/knowledge/index", json={"folder": "nope"})[0].status_code == 404
    assert call(app, "GET", "/api/v1/knowledge/chunks", params={"path": "../x.md"})[0].status_code == 404


# --- view logic (no browser) ---------------------------------------------------




def test_view_helpers():
    options = view.folder_options([FolderInfo(path="contracts", files=3), FolderInfo(path="", files=5, pending=1),
                                   FolderInfo(path="contracts/2026", files=1, pending=1)])
    assert options == {
        "": "knowledge/ · 5 files · 1 to index",
        "contracts": "knowledge/contracts/ · 3 files",
        "contracts/2026": "knowledge/contracts/2026/ · 1 file · 1 to index",
    }
    assert view.folder_options([]) == {"": "knowledge/"}
    assert view.breadcrumb("") == "knowledge/" and view.breadcrumb("a/b") == "knowledge/a/b/"
    assert view.short_path("contracts/2026/a.pdf", "contracts") == "2026/a.pdf"
    assert view.short_path("contracts/a.pdf", "") == "contracts/a.pdf"
    both = SearchHit(chunk_id=1, file_path="a.md", content="x", rrf_score=0.0323, distance=0.41,
                     rank_vec=2, rank_fts=1)
    assert view.score_line(both) == "score 0.0323 · meaning #2 (distance 0.410) · keywords #1"
    keywords_only = SearchHit(chunk_id=1, file_path="a.md", content="x", rrf_score=0.0161, rank_fts=2)
    assert view.score_line(keywords_only) == "score 0.0161 · meaning: – · keywords #2"
    state = IngestionState(folder="contracts", indexed=3, skipped=2, removed=1, errors=["x"])
    assert view.ingestion_summary(state) == "knowledge/contracts: 3 indexed · 2 unchanged · 1 removed · 1 failed"
    assert view.approx_tokens("a" * 400) == 100


# --- files and folders --------------------------------------------------------


def test_upload_delete_and_folders(app, project):
    # File system work is in the file API; the knowledge API is JSON only
    base = project.knowledge_dir
    res, _ = call(app, "POST", "/api/v1/files/knowledge", data={"sub_path": "contracts"},
                  files={"file": ("new.md", b"Fresh.", "text/markdown")})
    assert res.status_code == 200, res.text
    assert (res.json()["relative_path"], res.json()["replaced"]) == ("knowledge/contracts/new.md", False)
    res, _ = call(app, "POST", "/api/v1/files/knowledge", data={"sub_path": "contracts"},
                  files={"file": ("b.txt", b"Replaced.", "text/plain")})  # any type, not only .md
    assert res.json()["replaced"] and (base / "contracts" / "b.txt").read_text() == "Replaced."
    res, _ = call(app, "POST", "/api/v1/files/knowledge", files={"file": ("Offer #3.md", b"Hash in the name.")})
    assert res.status_code == 200 and (base / "Offer #3.md").is_file()
    # A placeholder's file (source_url) beside a file of that name from no
    # URL: both stay, the upload gets the URL's host in its name
    res, _ = call(app, "POST", "/api/v1/files/knowledge", data={"sub_path": "contracts", "source_url":
                  "https://www.pub.example/x/new.md"}, files={"file": ("new.md", b"Theirs.", "text/markdown")})
    assert (res.json()["relative_path"], res.json()["replaced"], res.json()["beside"]) == (
        "knowledge/contracts/new (pub.example).md", False, "knowledge/contracts/new.md")
    assert (base / "contracts" / "new.md").read_text() == "Fresh."
    from visual_agent_forge.backend.services.knowledge import sources
    assert sources.known(project, "https://www.pub.example/x/new.md") == "contracts/new (pub.example).md"
    # A file downloaded by hand: its URL is kept; the same URL again only
    # for that file (a newer version), not a second copy; no web address: refused
    res, _ = call(app, "POST", "/api/v1/files/knowledge", data={"sub_path": "contracts", "source_url":
                  "https://www.pub.example/x/new.md"}, files={"file": ("other.md", b"Copy.", "text/markdown")})
    assert res.status_code == 400 and "as knowledge/contracts/new (pub.example).md" in res.json()["detail"]
    res, _ = call(app, "POST", "/api/v1/files/knowledge", data={"sub_path": "contracts", "source_url":
                  "https://www.pub.example/x/new.md"}, files={"file": ("new (pub.example).md", b"V2", "text/markdown")})
    assert res.status_code == 200 and res.json()["replaced"]
    assert sources.known(project, "https://www.pub.example/x/new.md") == "contracts/new (pub.example).md"
    res, _ = call(app, "POST", "/api/v1/files/knowledge", data={"source_url": "pub.example/x"},
                  files={"file": ("x.md", b"X", "text/markdown")})
    assert res.status_code == 400 and "not a web address" in res.json()["detail"] and not (base / "x.md").exists()
    (base / "contracts" / "new (pub.example).md").unlink()
    assert call(app, "DELETE", "/api/v1/files/knowledge/Offer%20%233.md")[0].status_code == 204

    ingest(project)
    res, _ = call(app, "DELETE", "/api/v1/files/knowledge/a.md")
    assert res.status_code == 204
    assert not (base / "a.md").exists() and index_rows(project, "a.md") == (0, 0, 0)  # the index follows
    assert call(app, "DELETE", "/api/v1/files/knowledge/a.md")[0].status_code == 400

    res, _ = call(app, "POST", "/api/v1/files/folders/knowledge", json={"path": "contracts/2026"})
    assert res.status_code == 201 and res.json() == {"path": "contracts/2026"}
    assert (base / "contracts" / "2026").is_dir()
    assert call(app, "POST", "/api/v1/files/folders/knowledge", json={"path": "contracts/2026"})[0].status_code == 400

    res, _ = call(app, "GET", "/api/v1/knowledge/status")
    infos = {f["path"]: (f["files"], f["pending"]) for f in res.json()["folder_infos"]}
    assert infos == {"": (3, 0), "contracts": (3, 0), "contracts/2026": (0, 0)}  # b.txt, logo.png, new.md

    res, _ = call(app, "DELETE", "/api/v1/files/folders/knowledge", params={"path": "contracts"})
    assert res.status_code == 200 and res.json() == {"removed_from_index": 2}
    assert not (base / "contracts").exists() and index_rows(project, "contracts/new.md") == (0, 0, 0)
    assert call(app, "POST", "/api/v1/knowledge/files", files={"files": ("x.md", b"x")})[0].status_code in (404, 405)


def test_nothing_changes_while_an_indexing_run_is_on(app, project, monkeypatch):
    from visual_agent_forge.backend.services.knowledge import knowledge_status as ks

    monkeypatch.setattr(ks, "_not_while_indexing", lambda p: (_ for _ in ()).throw(ks.IngestionBusy("busy")))
    assert call(app, "DELETE", "/api/v1/files/knowledge/a.md")[0].status_code == 409
    assert (project.knowledge_dir / "a.md").exists()


def test_work_folders_of_a_session(app, project):
    res, _ = call(app, "POST", "/api/v1/files/folders/workbench", params={"session_id": "s1"},
                  json={"path": "drafts/2026"})
    assert res.status_code == 201 and (project.workbench_dir / "s1" / "drafts" / "2026").is_dir()
    for bad in ("../s2", "", ".hidden"):
        assert call(app, "POST", "/api/v1/files/folders/workbench", params={"session_id": "s1"},
                    json={"path": bad})[0].status_code == 400
    assert call(app, "POST", "/api/v1/files/folders/agents", json={"path": "x"})[0].status_code == 400
    res, _ = call(app, "DELETE", "/api/v1/files/folders/workbench", params={"session_id": "s1", "path": "drafts"})
    assert res.status_code == 200 and not (project.workbench_dir / "s1" / "drafts").exists()


@pytest.mark.parametrize("method,url,kwargs", [
    ("POST", "/api/v1/files/knowledge", {"data": {"sub_path": "../x"}, "files": {"file": ("a.md", b"x")}}),
    ("POST", "/api/v1/files/knowledge", {"files": {"file": (".env", b"x")}}),
    ("DELETE", "/api/v1/files/knowledge/..%2F..%2Fsecret.txt", {}),
    ("DELETE", "/api/v1/files/knowledge/contracts", {}),
    ("POST", "/api/v1/files/folders/knowledge", {"json": {"path": "../outside"}}),
    ("POST", "/api/v1/files/folders/knowledge", {"json": {"path": ".git"}}),
    ("DELETE", "/api/v1/files/folders/knowledge", {"params": {"path": ""}}),
    ("DELETE", "/api/v1/files/folders/knowledge", {"params": {"path": "../"}}),
])
def test_file_operations_stay_inside_the_knowledge_folder(app, project, method, url, kwargs):
    res, _ = call(app, method, url, **kwargs)
    assert res.status_code in (400, 404), res.text
    assert (project.knowledge_dir / "a.md").exists() and (project.knowledge_dir / "contracts").is_dir()


def test_upload_names_are_plain(project):
    result = save_uploads(project, "", [("sub/dir/evil.md", b"x"), ("C:\\temp\\win.md", b"y")])
    assert result.saved == ["evil.md", "win.md"]


def test_indexing_is_logged_per_run_and_file(project, caplog):
    caplog.set_level("INFO", logger="vaf")
    ingest(project)
    lines = [r.getMessage() for r in caplog.records if r.name == "vaf"]
    assert "Knowledge: indexing all folders (2 files)." in lines
    assert "Knowledge: indexed a.md (3 chunks" in "\n".join(lines)
    assert any(line.startswith("Knowledge: done in") and "2 indexed, 0 unchanged" in line for line in lines)


def test_pdf_and_word_files_are_converted(project, caplog):
    import pymupdf
    from zipfile import ZipFile

    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "Payment Terms", fontsize=22)
    page.insert_text((72, 120), "Invoice terms: 30 days.", fontsize=10)
    for row, cells in enumerate((("Item", "Price"), ("Workshop", "900"))):
        for col, cell in enumerate(cells):
            rect = pymupdf.Rect(72 + col * 120, 160 + row * 20, 192 + col * 120, 180 + row * 20)
            page.draw_rect(rect)
            page.insert_textbox(rect + (3, 3, 0, 0), cell, fontsize=10)
    pdf.new_page().insert_text((72, 72), "Late fees: 5 percent.", fontsize=10)
    pdf.save(project.knowledge_dir / "terms.pdf")
    # A minimal .docx (markitdown reads it with mammoth, headings included)
    body = ('<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Contract</w:t></w:r></w:p>'
            '<w:p><w:r><w:t>Payment within 30 days.</w:t></w:r></w:p>')
    with ZipFile(project.knowledge_dir / "contract.docx", "w") as docx:
        docx.writestr("[Content_Types].xml",
                      '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                      '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                      '<Default Extension="xml" ContentType="application/xml"/>'
                      '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-'
                      'officedocument.wordprocessingml.document.main+xml"/></Types>')
        docx.writestr("_rels/.rels",
                      '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                      '<Relationship Id="r1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                      'officeDocument" Target="word/document.xml"/></Relationships>')
        docx.writestr("word/document.xml",
                      '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/'
                      f'2006/main"><w:body>{body}</w:body></w:document>')

    caplog.set_level("INFO", logger="vaf")
    result = ingest(project)
    assert result.errors == [] and result.indexed == 4
    db = get_session_by_path(project.db_path)
    try:
        contents = {c.file_path: [] for c in db.query(ChunkModel).all()}
        for chunk in db.query(ChunkModel).all():
            contents[chunk.file_path].append(chunk.content)
    finally:
        db.close()
    pdf_text = "\n".join(contents["terms.pdf"])
    assert "Late fees: 5 percent." in pdf_text
    assert "# Payment Terms" in pdf_text  # a heading, found by its font size
    assert "|Workshop|900|" in pdf_text.replace(" ", "")  # the ruled table as a Markdown table
    assert "Payment within 30 days." in "\n".join(contents["contract.docx"])
    log = "\n".join(r.getMessage() for r in caplog.records if r.name == "vaf")
    assert "Knowledge: indexed terms.pdf (" in log and "converting" in log and "embedding" in log



def test_a_changed_embeddings_model_needs_a_rebuild(project, monkeypatch):
    from visual_agent_forge.backend.models.knowledge import KnowledgeIndex
    from visual_agent_forge.backend.services.knowledge import knowledge_service

    ingest(project)
    small = 64  # e.g. qwen3-embedding:0.6b instead of :4b
    monkeypatch.setattr(embeddings, "embed", lambda texts, model=None, stats=None: [[1.0] * small for _ in texts])
    monkeypatch.setattr(embeddings, "embed_one", lambda q, model=None: [1.0] * small)
    touch(project.knowledge_dir / "a.md", "Changed text.")

    update = ingest(project)  # a normal update cannot mix vectors of two models
    assert update.indexed == 0 and "returns 64 values per vector" in update.errors[0]
    assert "Rebuild the index" in update.errors[0]
    db = get_session_by_path(project.db_path)
    try:
        with pytest.raises(ValueError, match="Rebuild the index"):
            knowledge_service.search_hybrid(db, "payment")
    finally:
        db.close()

    rebuild = ingest(project, force=True)  # all files: a new index for the model
    assert (rebuild.indexed, rebuild.errors) == (2, [])
    db = get_session_by_path(project.db_path)
    try:
        assert db.get(KnowledgeIndex, 1).dim == small
        assert knowledge_service.search_hybrid(db, "contract")
    finally:
        db.close()

    # Another model with the same vector size: noticed by its name
    monkeypatch.setattr(settings, "DEFAULT_EMBEDDINGS_MODEL", "other-embedder")
    db = get_session_by_path(project.db_path)
    try:
        with pytest.raises(ValueError, match="built with .*, the embeddings model is now other-embedder"):
            knowledge_service.search_hybrid(db, "payment")
    finally:
        db.close()


def test_an_index_of_an_older_version_needs_a_rebuild(project):
    from visual_agent_forge.backend.models.knowledge import KnowledgeIndex

    ingest(project)
    db = get_session_by_path(project.db_path)
    try:
        db.delete(db.get(KnowledgeIndex, 1))  # as before the index was recorded
        db.commit()
    finally:
        db.close()
    touch(project.knowledge_dir / "a.md", "Changed text.")
    # A sub-folder alone cannot start a new index: its file to index fails
    touch(project.knowledge_dir / "contracts" / "b.txt", "Changed contract.")
    assert "older VAF version" in ingest(project, "contracts").errors[0]
    # The whole knowledge folder is indexed again by itself, no --force needed
    whole = ingest(project)
    assert (whole.indexed, whole.skipped, whole.errors) == (2, 0, [])
    assert whole.rebuilt and "older VAF version" in whole.rebuilt


def test_another_embeddings_model_indexes_every_file_again(project, monkeypatch):
    """embeddinggemma-2 set for a test (2026-12-10): reindex said every file
    was unchanged, and the search refused the index built with the old
    model. Unchanged files are kept only while the model is the same."""
    from visual_agent_forge.backend.services.knowledge import knowledge_service

    ingest(project)
    monkeypatch.setattr(settings, "DEFAULT_EMBEDDINGS_MODEL", "other-embedder")
    result = ingest(project)  # read when the ingestor is made, not at import
    assert (result.indexed, result.skipped, result.errors) == (2, 0, [])
    assert "built with" in result.rebuilt and "now other-embedder" in result.rebuilt
    db = get_session_by_path(project.db_path)
    try:
        assert knowledge_service.search_hybrid(db, "contract")
    finally:
        db.close()
    again = ingest(project)  # the same model: unchanged files stay
    assert (again.indexed, again.skipped, again.rebuilt) == (0, 2, None)


def test_vectors_use_the_whole_int8_range():
    import numpy as np
    from visual_agent_forge.backend.services.knowledge import vector_index

    vector = np.random.default_rng(1).normal(size=2560)
    vector /= np.linalg.norm(vector)  # like an embedding: values around 0.02
    encoded = np.frombuffer(vector_index.encode(vector), dtype=np.int8)
    assert np.abs(encoded).max() == 127 and len(np.unique(encoded)) > 150
    assert vector_index.encode([0.0, 0.0]) == bytes(2)


def test_a_running_rebuild_shows_files_it_has_not_reached_as_queued(project):
    from datetime import datetime, timezone

    from visual_agent_forge.backend.services.knowledge.knowledge_status import ingestion_tracker

    ingest(project)
    assert {f.status for f in file_statuses(project)[0]} == {"indexed", "unsupported"}

    ingestion_tracker._states[project.id] = IngestionState(
        running=True, force=True, started_at=datetime.now(timezone.utc)
    )
    try:
        files, counts = file_statuses(project)
        assert {f.path: f.status for f in files}["a.md"] == "queued"
        assert counts.queued == 2 and counts.indexed == 0
        ingest(project, folder="contracts", force=True)  # the rebuild reaches contracts/
        statuses = {f.path: f.status for f in file_statuses(project)[0]}
        assert statuses["contracts/b.txt"] == "indexed" and statuses["a.md"] == "queued"
        assert statuses["contracts/logo.png"] == "unsupported"
    finally:
        ingestion_tracker._states.pop(project.id, None)
    assert {f.path: f.status for f in file_statuses(project)[0]}["a.md"] == "indexed"  # no rebuild running


def test_slides_sheets_web_pages_and_books_are_converted(project):
    from zipfile import ZipFile

    import pandas as pd
    from pptx import Presentation

    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    slide.shapes.title.text = "Roadmap 2027"
    slide.placeholders[1].text = "Launch in March"
    slide.notes_slide.notes_text_frame.text = "Beta users get 20 percent off"
    deck.save(project.knowledge_dir / "deck.pptx")
    with pd.ExcelWriter(project.knowledge_dir / "prices.xlsx") as sheets:
        pd.DataFrame({"Item": ["Pump", "Tank"], "Price": [120.5, 899]}).to_excel(sheets, sheet_name="2026", index=False)
        pd.DataFrame({"Item": ["Hose"], "Price": [9.9]}).to_excel(sheets, sheet_name="Extras", index=False)
    (project.knowledge_dir / "stock.csv").write_text("item,count\nvalve,12\n", encoding="utf-8")
    (project.knowledge_dir / "returns.html").write_text(
        "<html><head><script>track()</script></head><body><h1>Returns</h1>"
        "<p>Within <b>30 days</b>.</p></body></html>", encoding="utf-8")
    with ZipFile(project.knowledge_dir / "garden.epub", "w") as book:
        book.writestr("mimetype", "application/epub+zip")
        book.writestr("META-INF/container.xml",
                      '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                      '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
                      '</rootfiles></container>')
        book.writestr("OEBPS/content.opf",
                      '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
                      '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Garden Book</dc:title></metadata>'
                      '<manifest><item id="c1" href="c1.xhtml" media-type="application/xhtml+xml"/></manifest>'
                      '<spine><itemref idref="c1"/></spine></package>')
        book.writestr("OEBPS/c1.xhtml", '<html xmlns="http://www.w3.org/1999/xhtml"><body>'
                      '<h1>Chapter 1: Soil</h1><p>Loam holds water well.</p></body></html>')

    result = ingest(project)
    assert result.errors == [] and result.indexed == 7  # with the fixture's a.md and b.txt
    db = get_session_by_path(project.db_path)
    try:
        chunks = [(c.file_path, c.content) for c in db.query(ChunkModel).all()]
    finally:
        db.close()
    text = {path: "\n".join(content for p, content in chunks if p == path) for path, _ in chunks}
    assert "# Roadmap 2027 (slide 1)" in text["deck.pptx"] and "<!--" not in text["deck.pptx"]
    assert "Launch in March" in text["deck.pptx"] and "Beta users get 20 percent off" in text["deck.pptx"]
    assert "| Tank | 899" in text["prices.xlsx"] and "| Hose | 9.9 |" in text["prices.xlsx"]
    assert "## Extras" in text["prices.xlsx"]  # each sheet a heading (the real chunker makes it the path)
    from markitdown import MarkItDown

    from visual_agent_forge.backend.services.knowledge.markdown_chunker import MarkdownChunker

    sheets = MarkdownChunker().chunk_markdown(MarkItDown().convert(str(project.knowledge_dir / "prices.xlsx")).text_content)
    assert [c["header_path"] for c in sheets] == ["2026", "Extras"]
    from visual_agent_forge.backend.services.knowledge.file_text import slide_headings as _slide_headings

    slides = _slide_headings("<!-- Slide number: 1 -->\n# Roadmap\nLaunch\n\n### Notes:\nSay hi\n\n"
                             "<!-- Slide number: 2 -->\nNo title here\n")
    assert [c["header_path"] for c in MarkdownChunker().chunk_markdown(slides)] == [
        "Roadmap (slide 1)", "Roadmap (slide 1) > Notes:", "Slide 2"]
    assert "| valve | 12 |" in text["stock.csv"]
    assert "Within **30 days**." in text["returns.html"] and "track()" not in text["returns.html"]
    assert "Loam holds water well." in text["garden.epub"]


def test_odt_files_are_converted_with_their_structure(project, tmp_path):
    from odf.opendocument import OpenDocumentText
    from odf.table import Table, TableCell, TableRow
    from odf.text import H, List, ListItem, P

    from visual_agent_forge.backend.services.knowledge import odf_reader

    doc = OpenDocumentText()
    doc.text.addElement(H(outlinelevel=1, text="Größe und Preise"))
    doc.text.addElement(P(text="Die Zahlung erfolgt in 30 Tagen."))
    items = List()
    for words in ("Erstens", "Zweitens"):
        item = ListItem()
        item.addElement(P(text=words))
        items.addElement(item)
    doc.text.addElement(items)
    table = Table()
    for cells in (("Posten", "Preis"), ("Workshop", "900")):
        row = TableRow()
        for value in cells:
            cell = TableCell()
            cell.addElement(P(text=value))
            row.addElement(cell)
        table.addElement(row)
    doc.text.addElement(table)
    path = project.knowledge_dir / "Angebot Größe.odt"
    doc.save(str(path))

    markdown = odf_reader.to_markdown(path)
    assert markdown.startswith("# Größe und Preise")
    assert "- Erstens\n- Zweitens" in markdown and "| Workshop | 900 |" in markdown
    result = ingest(project)
    assert result.errors == [] and result.indexed == 3


def test_opendocument_spreadsheets_and_presentations(project):
    from odf.draw import Frame, Page, TextBox
    from odf.opendocument import OpenDocumentPresentation, OpenDocumentSpreadsheet
    from odf.namespaces import PRESENTATIONNS
    from odf.presentation import Notes
    from odf.style import MasterPage, PageLayout
    from odf.table import Table, TableCell, TableRow
    from odf.text import P

    from visual_agent_forge.backend.services.knowledge import odf_reader

    sheets = OpenDocumentSpreadsheet()
    for name, rows in (("2026", [("Item", "Price"), ("Pump", "120.5"), ("Tank | XL", "899")]), ("Extras", [("Hose", "9.9")])):
        table = Table(name=name)
        for values in rows:
            row = TableRow()
            for value in values:
                cell = TableCell()
                cell.addElement(P(text=value))
                row.addElement(cell)
            row.addElement(TableCell(numbercolumnsrepeated=16382))  # empty to the sheet's end, as LibreOffice saves it
            table.addElement(row)
        table.addElement(TableRow(numberrowsrepeated=1048570))  # likewise the empty rows
        sheets.spreadsheet.addElement(table)
    sheets.save(str(project.knowledge_dir / "prices.ods"))

    deck = OpenDocumentPresentation()
    layout = PageLayout(name="layout")
    deck.automaticstyles.addElement(layout)
    master = MasterPage(name="master", pagelayoutname=layout)
    deck.masterstyles.addElement(master)
    for title, body, note in (("Roadmap 2027", "Launch in March", "Beta users get 20 percent off"), (None, "Questions?", None)):
        page = Page(masterpagename=master)
        if title:
            frame = Frame()
            frame.setAttrNS(PRESENTATIONNS, "class", "title")
            box = TextBox()
            box.addElement(P(text=title))
            frame.addElement(box)
            page.addElement(frame)
        frame = Frame()
        frame.setAttrNS(PRESENTATIONNS, "class", "outline")
        box = TextBox()
        box.addElement(P(text=body))
        frame.addElement(box)
        page.addElement(frame)
        if note:
            notes = Notes()
            frame = Frame()
            frame.setAttrNS(PRESENTATIONNS, "class", "notes")
            box = TextBox()
            box.addElement(P(text=note))
            frame.addElement(box)
            notes.addElement(frame)
            page.addElement(notes)
        deck.presentation.addElement(page)
    deck.save(str(project.knowledge_dir / "deck.odp"))

    table_md = odf_reader.to_markdown(project.knowledge_dir / "prices.ods")
    assert table_md == ("## 2026\n\n| Item | Price |\n| --- | --- |\n| Pump | 120.5 |\n| Tank \\| XL | 899 |"
                        "\n\n## Extras\n\n| Hose | 9.9 |\n| --- | --- |")
    slides = odf_reader.to_markdown(project.knowledge_dir / "deck.odp")
    assert slides == ("# Roadmap 2027 (slide 1)\n\nLaunch in March\n\n### Notes:\n\nBeta users get 20 percent off"
                      "\n\n# Slide 2\n\nQuestions?")
    result = ingest(project)
    assert result.errors == [] and result.indexed == 4


def test_an_older_index_gets_its_substring_table_from_the_chunks(tmp_path):
    """Databases from before the substring table: it is created and filled
    when the database is opened (no rebuild needed), the word table goes."""
    import sqlite3

    from visual_agent_forge.backend.core import database

    db_path = tmp_path / "old.db"
    get_session_by_path(db_path).close()
    database._engine_cache.pop(str(db_path))[0].dispose()
    with sqlite3.connect(db_path) as con:
        con.execute("DROP TABLE chunks_tri")
        con.execute("CREATE VIRTUAL TABLE chunks_fts USING fts5(content, file_path, header_path)")
        con.execute("INSERT INTO chunks (id, file_path, chunk_index, header_path, content) "
                    "VALUES (7, 'apollo.pdf', 0, '', 'Bodenproben entnommen')")
    db = get_session_by_path(db_path)
    try:
        rows = db.connection().execute(text(
            "SELECT rowid, file_path FROM chunks_tri WHERE chunks_tri MATCH '\"proben\"'")).all()
        tables = {r[0] for r in db.connection().execute(text("SELECT name FROM sqlite_master"))}
    finally:
        db.close()
    assert [tuple(r) for r in rows] == [(7, "apollo.pdf")] and "chunks_fts" not in tables


def test_a_search_scope_can_name_one_file(project):
    """The dossier check looks a quote up in the file it is cited for:
    among the whole folder's hits the right chunk was often missing."""
    from visual_agent_forge.backend.services.knowledge import knowledge_service

    (project.knowledge_dir / "contracts" / "b.txt.md").write_text("Contract with Miller, old.")
    (project.knowledge_dir / "contracts" / "c.txt").write_text("Contract with Smith.")
    ingest(project)
    db = get_session_by_path(project.db_path)
    try:
        def files(sub_path):
            return {r["file_path"] for r in knowledge_service.search_hybrid(db, "Contract with", sub_path, 10)}

        assert files("contracts") == {"contracts/b.txt", "contracts/b.txt.md", "contracts/c.txt"}
        assert files("contracts/b.txt") == {"contracts/b.txt"}  # not b.txt.md: the file, not a prefix
        assert files("knowledge/contracts/c.txt") == {"contracts/c.txt"}
        assert knowledge_service.search_scope(db, "contracts/") == ("contracts/", False)
        assert knowledge_service.search_scope(db, "contracts/none.txt") == ("contracts/none.txt/", False)
        assert files(".") >= {"a.md", "contracts/c.txt"}  # the whole knowledge base
    finally:
        db.close()
