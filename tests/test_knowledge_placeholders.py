"""Placeholders: a source a flow could not load waits in its folder for the
file the person downloads by hand, and the file keeps the URL."""

import pytest

from tool_helpers import run_tool, workbench  # noqa: F401
from visual_agent_forge.backend.forge.tools.library import knowledge_add as tool
from visual_agent_forge.backend.forge.tools.library.knowledge_list_files import knowledge_list_files
from visual_agent_forge.backend.services.knowledge import knowledge_status, placeholders, sources, web_import

URL = "https://publisher.example/paper.pdf"


@pytest.fixture
def indexing(monkeypatch):
    started = []
    monkeypatch.setattr(web_import.ingestion_tracker, "start", lambda project, folder, force: started.append(folder))
    return started


@pytest.fixture
def blocked(monkeypatch):
    def refuse(project, session_id, url, _json_output):
        raise RuntimeError("403 Forbidden")
    monkeypatch.setattr(tool, "download_file", refuse)


def test_a_url_not_loaded_leaves_a_placeholder_only_when_asked(workbench, indexing, blocked):  # noqa: F811
    project = workbench.project
    text = run_tool(tool.knowledge_add, project, source=URL, folder="ontology")
    assert "403 Forbidden" in text and placeholders.listed(project) == []

    text = run_tool(tool.knowledge_add, project, source=URL, folder="ontology", placeholder_if_failed=True,
                    title="A paper")
    assert "403 Forbidden · A placeholder waits in knowledge/ontology" in text
    [waiting] = placeholders.listed(project)
    assert (waiting.url, waiting.folder, waiting.title, waiting.error) == (URL, "ontology", "A paper", "403 Forbidden")
    assert waiting.created_at.tzinfo is not None  # the view subtracts it from an aware now
    # Listed in its folder, which exists now, and counted there
    status = knowledge_status.knowledge_status(project, "ontology")
    assert [p.url for p in status.placeholders] == [URL]
    assert {i.path: i.not_loaded for i in status.folder_infos} == {"": 1, "ontology": 1}
    assert knowledge_status.knowledge_status(project, "").placeholders[0].url == URL


def test_the_uploaded_file_keeps_the_url(workbench, indexing, blocked):  # noqa: F811
    project = workbench.project
    run_tool(tool.knowledge_add, project, source=URL, folder="ontology", placeholder_if_failed=True)
    (project.knowledge_dir / "ontology" / "paper.pdf").write_bytes(b"%PDF-1.4 x")
    with pytest.raises(ValueError, match="not a file"):
        placeholders.fill(project, URL, "ontology/other.pdf")
    placeholders.fill(project, URL + "#page=2", "ontology/paper.pdf")  # either spelling
    assert placeholders.listed(project) == [] and sources.known(project, URL) == "ontology/paper.pdf"
    with pytest.raises(ValueError, match="No placeholder"):
        placeholders.fill(project, URL, "ontology/paper.pdf")


def test_a_work_file_with_its_url_fills_the_placeholder(workbench, indexing, blocked):  # noqa: F811
    """Trico: 'here is the PDF the flow could not load'."""
    project = workbench.project
    run_tool(tool.knowledge_add, project, source=URL, folder="ontology", placeholder_if_failed=True)
    (workbench.root / "s1" / "child" / "paper.pdf").write_bytes(b"%PDF-1.4 x")
    data = run_tool(tool.knowledge_add, project, json_output=True, source="paper.pdf", folder="ontology",
                    url=URL).data
    assert data["path"] == "ontology/paper.pdf"
    assert placeholders.listed(project) == [] and sources.known(project, URL) == "ontology/paper.pdf"
    # The URL has its file now: a second one is refused
    (workbench.root / "s1" / "child" / "copy.pdf").write_bytes(b"%PDF-1.4 y")
    assert "in the knowledge base already" in run_tool(tool.knowledge_add, project, source="copy.pdf", url=URL)
    assert "for a work file" in run_tool(tool.knowledge_add, project, source=URL, url=URL)


def test_a_later_load_ends_it_and_removing_or_a_deleted_folder_too(workbench, indexing, blocked):  # noqa: F811
    project = workbench.project
    run_tool(tool.knowledge_add, project, source=URL, folder="ontology", placeholder_if_failed=True)
    (project.knowledge_dir / "ontology" / "p.pdf").write_bytes(b"%PDF")
    sources.remember(project, "ontology/p.pdf", URL)  # what a successful load does
    assert placeholders.listed(project) == []

    placeholders.note(project, URL, "ontology", None, "403")
    assert placeholders.remove(project, URL) is True and placeholders.remove(project, URL) is False
    placeholders.note(project, URL, "ontology/deep", None, "403")
    (project.knowledge_dir / "ontology" / "deep").mkdir()
    knowledge_status.delete_folder(project, "ontology")
    assert placeholders.listed(project) == []


def test_knowledge_list_files_names_them(workbench, indexing, blocked):  # noqa: F811
    project = workbench.project
    run_tool(tool.knowledge_add, project, source=URL, folder="ontology", placeholder_if_failed=True, title="A paper")
    data = run_tool(knowledge_list_files, project, json_output=True, folder="ontology").data
    assert data["files"] == []
    assert data["not_loaded"] == [{"url": URL, "folder": "ontology", "title": "A paper", "error": "403 Forbidden"}]
    text = run_tool(knowledge_list_files, project, folder="ontology")
    assert "1 sources not loaded" in text and f"- A paper: {URL} (in knowledge/ontology; 403 Forbidden)" in text
    assert run_tool(knowledge_list_files, project, json_output=True, folder="").data["not_loaded"][0]["url"] == URL
