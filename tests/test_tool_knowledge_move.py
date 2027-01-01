"""knowledge_move and knowledge_delete: what the move button of Knowledge › Files does, for
Trico sorting a folder by subject; it changes the project, so a call needs
approval. The index side (chunks, vectors, URL) is tested in
test_knowledge_move.py."""

from tool_helpers import run_tool, workbench  # noqa: F401
from visual_agent_forge.backend.forge.tools.library.knowledge_move import knowledge_move
from visual_agent_forge.backend.services.knowledge import knowledge_status, sources


def _files(project, *names):
    for name in names:
        path = project.knowledge_dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# {name}\n", encoding="utf-8")


def test_moves_into_a_new_folder_keeps_urls_and_names_the_ones_refused(workbench):  # noqa: F811
    project = workbench.project
    _files(project, "ontology/owl.md", "ontology/rdf.md", "ontology/notes.md", "ontology/finance/notes.md")
    sources.remember(project, "ontology/owl.md", "https://www.w3.org/TR/owl2-primer/")
    data = run_tool(knowledge_move, project, json_output=True, folder="knowledge/ontology/finance",
                    paths=["knowledge/ontology/owl.md", "ontology/rdf.md", "ontology/notes.md",
                           "ontology/rdf.md", "ontology/gone.md"]).data
    assert data["folder"] == "ontology/finance"
    assert data["moved"] == [{"from": "ontology/owl.md", "to": "ontology/finance/owl.md"},
                             {"from": "ontology/rdf.md", "to": "ontology/finance/rdf.md"}]
    assert [f["path"] for f in data["failed"]] == ["ontology/notes.md", "ontology/gone.md"]
    assert "has a file named 'notes.md' already" in data["failed"][0]["error"]
    assert (project.knowledge_dir / "ontology" / "notes.md").is_file()  # refused: stays
    assert sources.known(project, "https://www.w3.org/TR/owl2-primer/") == "ontology/finance/owl.md"

    _files(project, "ontology/kg.md")
    text = str(run_tool(knowledge_move, project, paths=["ontology/kg.md", "ontology/gone.md"], folder="ontology/ai"))
    assert "Moved 1 of 2 files to knowledge/ontology/ai" in text
    assert "Not moved:\n- ontology/gone.md: " in text


def test_needs_approval_and_waits_for_the_index(workbench, monkeypatch):  # noqa: F811
    project = workbench.project
    _files(project, "a.md")
    refused = run_tool(knowledge_move, project, approve=lambda *a, **k: _deny(), paths=["a.md"], folder="x")
    assert refused.is_error and (project.knowledge_dir / "a.md").is_file()

    class Busy:
        running = True
    monkeypatch.setattr(knowledge_status.ingestion_tracker, "get", lambda project_id: Busy())
    text = run_tool(knowledge_move, project, paths=["a.md"], folder="x")
    assert text.is_error and "Wait until the indexing run has finished" in str(text)
    assert (project.knowledge_dir / "a.md").is_file()


def _deny():
    from visual_agent_forge.backend.services.approval_service import ApprovalDecision

    return ApprovalDecision(approved=False, status="denied")


def test_stays_inside_the_knowledge_folder(workbench):  # noqa: F811
    project = workbench.project
    _files(project, "a.md")
    outside = project.knowledge_dir.parent / "secret.md"
    outside.write_text("x", encoding="utf-8")
    data = run_tool(knowledge_move, project, json_output=True, folder="sorted",
                    paths=["../secret.md", str(outside), "/etc/hosts"]).data
    assert data["moved"] == [] and len(data["failed"]) == 3
    assert all("not a file in the knowledge folder" in f["error"] for f in data["failed"])
    assert outside.is_file()
    for folder in ("../escape", "a/../../escape"):
        refused = run_tool(knowledge_move, project, paths=["a.md"], folder=folder)
        assert refused.is_error, folder
    assert (project.knowledge_dir / "a.md").is_file() and not (project.knowledge_dir.parent / "escape").exists()


# --- knowledge_delete: the bin of Knowledge › Files, for a flow after its review ---


def test_delete_removes_files_with_their_urls_and_names_the_rest(workbench):  # noqa: F811
    from visual_agent_forge.backend.forge.tools.library.knowledge_delete import knowledge_delete

    project = workbench.project
    _files(project, "ontology/a.md", "ontology/b.md")
    sources.remember(project, "ontology/a.md", "https://a.example/paper")
    data = run_tool(knowledge_delete, project, json_output=True,
                    paths=["knowledge/ontology/a.md", "ontology/a.md", "ontology/gone.md", "../secret.md"]).data
    assert data["deleted"] == ["ontology/a.md"]
    assert [f["path"] for f in data["failed"]] == ["ontology/gone.md", "../secret.md"]
    assert not (project.knowledge_dir / "ontology" / "a.md").exists()
    assert (project.knowledge_dir / "ontology" / "b.md").is_file()
    assert sources.known(project, "https://a.example/paper") is None
    # A review with nothing ticked deletes nothing
    assert run_tool(knowledge_delete, project, json_output=True, paths=[]).data == {"deleted": [], "failed": []}
    refused = run_tool(knowledge_delete, project, approve=lambda *a, **k: _deny(), paths=["ontology/b.md"])
    assert refused.is_error and (project.knowledge_dir / "ontology" / "b.md").is_file()


# --- knowledge_metadata: what a flow found, for Knowledge › Files ---


def test_metadata_keeps_data_read_marks_unmarks_and_stays_inside(workbench):  # noqa: F811
    from visual_agent_forge.backend.core.database import get_session_by_path
    from visual_agent_forge.backend.forge.tools.library.knowledge_metadata import knowledge_metadata
    from visual_agent_forge.backend.services.knowledge import file_metadata
    from visual_agent_forge.schemas.knowledge import SaveMetadataRequest

    project = workbench.project
    _files(project, "a.md", "b.md", "c.md")
    (project.knowledge_dir.parent / "secret.md").write_text("x", encoding="utf-8")

    def stored():
        db = get_session_by_path(project.db_path)
        try:
            return file_metadata.of(db)
        finally:
            db.close()
    # c.md: a person saved its data before; a flow never overwrites it
    file_metadata.save(project, SaveMetadataRequest(path="c.md", title="Mine", year="2020"))
    read = {"title": "Read title", "authors": ["A. Author", ""], "year": 2021, "published_in": None,
            "doi": "https://doi.org/10.1/x", "kind": "novel"}
    data = run_tool(knowledge_metadata, project, json_output=True,
                    found={"knowledge/a.md": read, "c.md": read, "../secret.md": read},
                    attention={"b.md": "", "/etc/hosts": "x", "a.md": "no title found in the text"}).data
    assert data == {"noted": ["a.md", "c.md", "b.md"], "not_found": ["../secret.md", "etc/hosts"]}
    meta = stored()
    a = meta["a.md"]
    assert (a.title, a.authors, a.year, a.doi, a.kind, a.edited, a.attention) == (
        "Read title", ["A. Author"], "2021", "10.1/x", None, False, "no title found in the text")
    assert (meta["b.md"].title, meta["b.md"].attention) == (None, "check this file")
    assert (meta["c.md"].title, meta["c.md"].year, meta["c.md"].edited) == ("Mine", "2020", True)
    # Read again and found fine: the mark ends, the data stays
    assert run_tool(knowledge_metadata, project, json_output=True, checked=["a.md"]).data["noted"] == []
    assert (stored()["a.md"].attention, stored()["a.md"].title, stored()["b.md"].attention) == (
        None, "Read title", "check this file")
