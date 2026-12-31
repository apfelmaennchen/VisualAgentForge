"""knowledge_list_files: every file of the knowledge base with its URL,
retrieval date, language and first heading, so an agent lists its sources
without guessing search queries until each file has turned up."""

from pathlib import Path

from tool_helpers import run_tool, workbench  # noqa: F401
from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.forge.tools.library.knowledge_list_files import knowledge_list_files
from visual_agent_forge.backend.models.knowledge import ChunkModel, KnowledgeFile
from visual_agent_forge.backend.services.knowledge import sources


def _knowledge(workbench) -> None:  # noqa: F811
    project = workbench.project
    base = Path(project.knowledge_dir)
    for rel in ("papers/ontology.pdf", "papers/notes.md", "web/Sourdough basics.md", "photo.heic"):
        (base / rel).parent.mkdir(parents=True, exist_ok=True)
        (base / rel).write_bytes(b"x")
    db = get_session_by_path(project.db_path)
    db.add_all([
        KnowledgeFile(file_path="papers/ontology.pdf", chunks=2, language="en"),
        ChunkModel(file_path="papers/ontology.pdf", chunk_index=0, header_path="Root", content="arXiv:1201.4089"),
        ChunkModel(file_path="papers/ontology.pdf", chunk_index=1,
                   header_path="Ontology Matching > Introduction", content="text"),
        KnowledgeFile(file_path="web/Sourdough basics.md", chunks=1, language="de"),
        ChunkModel(file_path="web/Sourdough basics.md", chunk_index=0, header_path="Sauerteig", content="Mehl"),
    ])
    db.commit()
    db.close()
    sources.remember(project, "papers/ontology.pdf", "https://arxiv.org/pdf/1201.4089v3.pdf")


def test_each_file_with_what_is_known_about_it(workbench):  # noqa: F811
    _knowledge(workbench)
    files = run_tool(knowledge_list_files, workbench.project, json_output=True).data["files"]
    by_path = {f["path"]: f for f in files}
    assert list(by_path) == ["papers/notes.md", "papers/ontology.pdf", "photo.heic", "web/Sourdough basics.md"]
    paper = by_path["papers/ontology.pdf"]
    assert paper["source"] == "https://arxiv.org/pdf/1201.4089v3.pdf" and len(paper["retrieved_at"]) == 10
    assert paper | {"retrieved_at": None} == {
        "path": "papers/ontology.pdf", "status": "changed", "source": "https://arxiv.org/pdf/1201.4089v3.pdf",
        "retrieved_at": None, "language": "en", "chunks": 2, "first_heading": "Ontology Matching",
        "checked": None, "attention": None}
    # The same fields for every file, null where nothing is known
    assert by_path["papers/notes.md"] == {
        "path": "papers/notes.md", "status": "not_indexed", "source": None, "retrieved_at": None,
        "language": None, "chunks": 0, "first_heading": None, "checked": None, "attention": None}
    assert by_path["photo.heic"]["status"] == "unsupported"
    # What a person checked in Knowledge › Files, and a flow's mark
    from visual_agent_forge.backend.services.knowledge import file_metadata
    from visual_agent_forge.schemas.knowledge import SaveMetadataRequest
    file_metadata.save(workbench.project, SaveMetadataRequest(path="papers/ontology.pdf", title="Ontology Matching",
                                                              authors=["J. Euzenat"], year="2013", kind="book",
                                                              url="https://arxiv.org/pdf/1201.4089v3.pdf"))
    file_metadata.note(workbench.project, attention={"papers/notes.md": "no title found in the text"})
    files = run_tool(knowledge_list_files, workbench.project, json_output=True).data["files"]
    by_path = {f["path"]: f for f in files}
    assert by_path["papers/ontology.pdf"]["checked"] == {
        "title": "Ontology Matching", "authors": ["J. Euzenat"], "year": "2013", "published_in": None,
        "doi": None, "kind": "book"}
    assert (by_path["papers/notes.md"]["checked"], by_path["papers/notes.md"]["attention"]) == (
        None, "no title found in the text")
    text = run_tool(knowledge_list_files, workbench.project)
    assert "Checked: Ontology Matching (J. Euzenat, 2013)" in text
    assert "Needs attention: no title found in the text" in text


def test_one_folder_and_the_text_a_chat_model_reads(workbench):  # noqa: F811
    _knowledge(workbench)
    text = str(run_tool(knowledge_list_files, workbench.project, folder="knowledge/papers"))
    assert text.startswith("2 files in knowledge/papers:")
    assert "- papers/ontology.pdf (changed, 2 chunks, en): Ontology Matching\n" \
           "  Source: https://arxiv.org/pdf/1201.4089v3.pdf, retrieved " in text
    assert "web/" not in text
    missing = run_tool(knowledge_list_files, workbench.project, folder="nowhere")
    assert missing.is_error and "does not exist" in str(missing)
    outside = run_tool(knowledge_list_files, workbench.project, folder="../workbench")
    assert outside.is_error
