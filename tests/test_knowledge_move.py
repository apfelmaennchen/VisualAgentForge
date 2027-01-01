"""Moving a knowledge file into another folder: its chunks, vectors, full
text, record and source URL go along, so it stays indexed and keeps its
URL (moved outside VAF it counted as deleted and new, lost the URL and was
embedded again)."""

import pytest

from test_knowledge_index import index_rows, ingest, project  # noqa: F401
from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.services.knowledge import knowledge_service, sources
from visual_agent_forge.backend.services.knowledge.knowledge_status import (
    IngestionBusy,
    KnowledgePathError,
    file_statuses,
    ingestion_tracker,
    move_file,
)
from visual_agent_forge.schemas.knowledge import IngestionState


def test_a_moved_file_stays_indexed_with_its_url(project):  # noqa: F811
    ingest(project)
    sources.remember(project, "a.md", "https://example.org/terms")
    before = index_rows(project, "a.md")
    assert before == (3, 3, 3)

    assert move_file(project, "a.md", "contracts") == "contracts/a.md"
    assert (project.knowledge_dir / "contracts" / "a.md").is_file() and not (project.knowledge_dir / "a.md").exists()
    assert index_rows(project, "contracts/a.md") == before and index_rows(project, "a.md") == (0, 0, 0)
    status = {f.path: f for f in file_statuses(project)[0]}
    assert status["contracts/a.md"].status == "indexed" and status["contracts/a.md"].source == "https://example.org/terms"
    assert sources.known(project, "https://example.org/terms") == "contracts/a.md"
    # Nothing to index again, and the search finds it in its new folder
    assert ingest(project).indexed == 0
    db = get_session_by_path(project.db_path)
    try:
        hits = knowledge_service.search_hybrid(db, "Payment terms", "contracts", 10)
    finally:
        db.close()
    assert "contracts/a.md" in {h["file_path"] for h in hits}

    assert move_file(project, "contracts/a.md", "") == "a.md"  # and back to the top


def test_what_it_refuses(project):  # noqa: F811
    ingest(project)
    (project.knowledge_dir / "contracts" / "a.md").write_text("another a")
    with pytest.raises(KnowledgePathError, match="has a file named 'a.md' already"):
        move_file(project, "a.md", "contracts")
    with pytest.raises(KnowledgePathError, match="already"):
        move_file(project, "contracts/b.txt", "contracts")
    with pytest.raises(KnowledgePathError, match="not a file"):
        move_file(project, "nothing.md", "contracts")
    with pytest.raises(KnowledgePathError):
        move_file(project, "a.md", "missing-folder")
    assert (project.knowledge_dir / "a.md").is_file()  # nothing moved

    ingestion_tracker._states[project.id] = IngestionState(running=True)
    try:
        with pytest.raises(IngestionBusy):
            move_file(project, "a.md", "contracts")
    finally:
        ingestion_tracker._states.pop(project.id, None)


def test_a_file_before_any_vectors_moves_too(project):  # noqa: F811
    """No file embedded yet: there is no vector table to update."""
    assert move_file(project, "a.md", "contracts") == "contracts/a.md"
