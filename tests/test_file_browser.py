"""The file browser: GET /files/list/{area} lists one folder of the work
folder or of knowledge/ (hidden entries left out, never outside the area),
and the other file routes take its paths without a session."""

import asyncio

import httpx
import pytest
from fastapi import FastAPI

from flow_helpers import make_project
from visual_agent_forge.backend.api.v1.endpoints import files as files_endpoint
from visual_agent_forge.backend.core.project_loader import get_current_project
from visual_agent_forge.frontend.api_clients.backend_api_client.files_client import FilesClient
from visual_agent_forge.frontend.components.file_browser import csv_rows, size_text
from visual_agent_forge.schemas.files import FileEntry


def call(project, work):
    app = FastAPI()
    app.include_router(files_endpoint.router, prefix="/api/v1/files")
    app.dependency_overrides[get_current_project] = lambda: project

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as client:
            return await work(FilesClient(client, "http://t"))

    return asyncio.run(run())


@pytest.fixture
def project(tmp_path):
    project = make_project(tmp_path)
    session = tmp_path / "workbench" / "trico"
    (session / "letters").mkdir(parents=True)
    (session / "invoice.pdf").write_bytes(b"%PDF-1.7 x")
    (session / "letters" / "a.md").write_text("# A")
    (session / ".secret").write_text("hidden")
    (tmp_path / "workbench" / "flow-x-1").mkdir()
    (tmp_path / "knowledge" / "contracts").mkdir(parents=True)
    (tmp_path / "knowledge" / "contracts" / "miller.txt").write_text("Terms.")
    (tmp_path / ".env").write_text("IMAP_PASSWORD=x")
    return project


def test_folders_first_hidden_left_out(project):
    root, session, missing = call(project, lambda f: asyncio.gather(
        f.list_folder("workbench"), f.list_folder("workbench", "trico"), f.list_folder("workbench", "new-session")))
    assert [e.name for e in root[0].entries] == ["flow-x-1", "trico"]
    listing = session[0]
    assert listing.path == "trico" and [(e.name, e.is_dir, e.path) for e in listing.entries] == [
        ("letters", True, "trico/letters"), ("invoice.pdf", False, "trico/invoice.pdf")]
    assert listing.entries[0].size == 1 and listing.entries[1].size == 10
    assert missing[0].exists is False and missing[0].entries == []  # a session that saved nothing yet


@pytest.mark.parametrize("path", ["../", "../../", "trico/../..", ".git", "trico/.secret"])
def test_never_outside_the_area_or_into_hidden_folders(project, path):
    listing, err = call(project, lambda f: f.list_folder("workbench", path))
    assert listing is None and "not a valid folder" in err


def test_only_work_and_knowledge_are_browsed(project):
    listing, err = call(project, lambda f: f.list_folder("agents"))
    assert listing is None and "work and knowledge" in err
    knowledge, _ = call(project, lambda f: f.list_folder("knowledge", "contracts"))
    assert [e.path for e in knowledge.entries] == ["contracts/miller.txt"]


def test_its_paths_work_for_download_upload_folders_and_delete(project, tmp_path):
    async def work(f):
        data, err = await f.download_file("workbench", "trico/letters/a.md")
        assert data == b"# A" and err is None
        await f.upload_file("workbench", "note.txt", b"hi", sub_path="trico/letters")
        created, _ = await f.create_folder("workbench", "trico/new")
        assert created == "trico/new"
        assert (await f.delete_file("workbench", "trico/invoice.pdf"))[0] is True
        await f.delete_folder("workbench", "trico/new")
        return (await f.list_folder("workbench", "trico/letters"))[0]

    listing = call(project, work)
    assert [e.name for e in listing.entries] == ["a.md", "note.txt"]
    assert not (tmp_path / "workbench" / "trico" / "invoice.pdf").exists()
    assert not (tmp_path / "workbench" / "trico" / "new").exists()


def test_sizes_and_csv_tables():
    assert size_text(FileEntry(name="a", path="a", is_dir=False, size=2048)) == "2.0 KB"
    assert size_text(FileEntry(name="d", path="d", is_dir=True, size=1)) == "1 item"
    assert csv_rows("name;city\nPetra;Hamburg\n") == [["name", "city"], ["Petra", "Hamburg"]]
    assert csv_rows("a,b\n1,2\n") == [["a", "b"], ["1", "2"]]


def test_a_work_file_goes_into_the_knowledge_base(project, tmp_path, monkeypatch):
    """Copied into knowledge/ (the work file stays) and indexed in the
    background; a running index update takes it next time instead."""
    from visual_agent_forge.backend.services.knowledge import knowledge_status as ks

    started = []
    monkeypatch.setattr(ks.ingestion_tracker, "start", lambda project, folder, force: started.append(folder))
    result, indexing = ks.add_work_file(project, "trico/letters/a.md", "contracts")
    assert result.saved == ["contracts/a.md"] and indexing and started == ["contracts"]
    assert (tmp_path / "knowledge" / "contracts" / "a.md").read_text() == "# A"
    assert (tmp_path / "workbench" / "trico" / "letters" / "a.md").exists()

    def busy(project, folder, force):
        raise ks.IngestionBusy("running")

    monkeypatch.setattr(ks.ingestion_tracker, "start", busy)
    monkeypatch.setattr(ks.ingestion_tracker, "_queued", {})  # the queue stays this test's
    assert ks.add_work_file(project, "trico/letters/a.md")[1] is False  # saved, indexed after the run

    for path, problem in (("trico/nothing.pdf", "No work file"), ("../.env", "No work file"),
                          ("trico/../../.env", "No work file")):
        with pytest.raises(ks.KnowledgePathError, match=problem):
            ks.add_work_file(project, path)
    (tmp_path / "workbench" / "trico" / "photo.png").write_bytes(b"png")
    with pytest.raises(ks.KnowledgePathError, match="would not be searchable"):
        ks.add_work_file(project, "trico/photo.png")


def test_definition_paths_by_id_reach_sub_folders(project):
    """Agents, tasks and flows may sit in sub-folders; the inspectors find
    their file by id and save it where it is."""
    (project.tasks_dir / "hr").mkdir(parents=True)
    (project.tasks_dir / "hr" / "check.task.md").write_text("---\nname: c\n---\nCheck.")
    (project.tasks_dir / "mail.md").write_text("---\nname: m\n---\nMail.")

    async def work(files):
        paths, err = await files.definition_paths("tasks")
        text, _ = await files.download_as_text("tasks", paths["check"])
        _, save_err = await files.save_file_content("tasks", paths["check"], "---\nname: c\n---\nChanged.")
        knowledge = await files.definition_paths("knowledge")
        return paths, err, text, save_err, knowledge

    paths, err, text, save_err, knowledge = call(project, work)
    # The built-in tasks of Build a flow too, where a project copy would go
    assert err is None and paths == {"check": "hr/check.task.md", "mail": "mail.md",
                                     "vaf_correct_flow": "vaf_correct_flow.md", "vaf_draft_flow": "vaf_draft_flow.md",
                                     "vaf_review_flow": "vaf_review_flow.md"}
    assert text.endswith("Check.") and save_err is None
    assert (project.tasks_dir / "hr" / "check.task.md").read_text().endswith("Changed.")
    assert not (project.tasks_dir / "check.md").exists()
    assert knowledge[0] is None and knowledge[1]  # only for definition folders
