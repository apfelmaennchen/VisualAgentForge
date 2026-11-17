"""Files added to knowledge/ while an index update runs: that run read its
file list when it started, so their folder gets a run of its own right
after it (a flow adding sources one by one; before, they waited for a
person to press Update index)."""

import threading
import time
from types import SimpleNamespace

from flow_helpers import make_project
from visual_agent_forge.backend.services.knowledge import knowledge_status as ks


def test_files_added_during_a_run_are_indexed_right_after_it(tmp_path, monkeypatch):
    project = make_project(tmp_path)
    folder = tmp_path / "knowledge" / "sources"
    folder.mkdir(parents=True)
    (folder / "first.md").write_text("# First", encoding="utf-8")
    release, scanned = threading.Event(), threading.Event()
    scans: list[list[str]] = []

    class Ingestor:
        """Reads the file list at the start, as the real one does; the
        first run waits until the test has added its files."""

        def __init__(self, db):
            pass

        def ingest_directory(self, base, sub, force=False, progress=None):
            scans.append(sorted(p.name for p in (base / sub).iterdir()))
            if len(scans) == 1:
                scanned.set()
                release.wait(5)
            return SimpleNamespace(indexed=len(scans[-1]), skipped=0, removed=0, errors=[])

    monkeypatch.setattr(ks, "KnowledgeIngestor", Ingestor)
    tracker = ks.IngestionTracker()
    assert tracker.start_or_queue(project, "sources") is True
    assert scanned.wait(5)  # the run has read its file list
    for name in ("a.md", "b.md", "c.md"):
        (folder / name).write_text(f"# {name}", encoding="utf-8")
        assert tracker.start_or_queue(project, "sources") is False  # queued once, not three times
    release.set()

    deadline = time.monotonic() + 5
    while (len(scans) < 2 or tracker.get(project.id).running) and time.monotonic() < deadline:
        time.sleep(0.02)
    assert scans == [["first.md"], ["a.md", "b.md", "c.md", "first.md"]]
    assert not tracker._queued  # nothing left over
