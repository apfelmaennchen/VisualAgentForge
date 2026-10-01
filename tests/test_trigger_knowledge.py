"""Knowledge triggers: a run per document once it is indexed, new or
changed; a rebuild of the index starts nothing."""

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from flow_helpers import make_project
from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.models.knowledge import KnowledgeFile
from visual_agent_forge.backend.services.flows import flow_run_repository as repo
from visual_agent_forge.backend.services.flows import trigger_store
from visual_agent_forge.backend.services.flows import trigger_service as service_module
from visual_agent_forge.backend.services.flows.flow_check_service import check_flow
from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderService
from visual_agent_forge.backend.services.flows.trigger_service import TriggerService
from visual_agent_forge.schemas.flow_runs import FlowRunState, FlowRunStatus
from visual_agent_forge.schemas.flows import FlowConfig

KEY = ("p1", "docs", "knowledge")
CLOCK = {"t": datetime.now(timezone.utc)}


@pytest.fixture
def project(tmp_path):
    return make_project(tmp_path)


@pytest.fixture
def started(monkeypatch):
    calls = []

    async def start(project, flow_id, request):
        calls.append(request.inputs)
        run = FlowRunState(execution_id=f"run-{len(calls)}", flow_id=flow_id, session_id="s",
                           status=FlowRunStatus.RUNNING)
        repo.save_run(project.db_path, run, run.model_dump_json())
        return run

    monkeypatch.setattr(service_module.flow_run_manager, "start", start)
    return calls


def index(project, path, size=100, mtime=1.0, error=None, chunks=3):
    """What the indexer writes after a file (a later one each time)."""
    # Now, and later than the previous entry (two entries in the same microsecond stay ordered)
    CLOCK["t"] = max(CLOCK["t"] + timedelta(microseconds=1), datetime.now(timezone.utc))
    db = get_session_by_path(project.db_path)
    try:
        record = db.get(KnowledgeFile, path) or KnowledgeFile(file_path=path)
        record.size, record.mtime, record.chunks, record.error = size, mtime, chunks, error
        record.language, record.indexed_at = "en", CLOCK["t"]
        db.merge(record)
        db.commit()
    finally:
        db.close()


def write_flow(project, trigger_yaml, inputs_yaml="    inputs:\n      document: '{{ file.path }}'\n"):
    project.flows_dir.mkdir(parents=True, exist_ok=True)
    (project.flows_dir / "docs.md").write_text(
        f"---\nname: docs\ntriggers:\n{trigger_yaml}{inputs_yaml}steps:\n"
        "  - id: s\n    type: script\n    script: noop\n---\n```python\ndef noop():\n    return 1\n```\n"
    )
    return FlowLoaderService().load_flow_by_id("docs", project.path).triggers[0]


def switched_on(project, trigger):
    """On, with the baseline, like the switch (no loop of its own)."""
    trigger_store.set_enabled(project.db_path, "docs", trigger.id, True, service_module.now_utc())
    service = TriggerService()
    asyncio.run(service._knowledge_baseline(project, "docs", trigger))
    return service


def look(project, trigger, service):
    asyncio.run(service._look_knowledge(KEY, project, "docs", trigger))


def finish_runs(project, started):
    for number in range(1, len(started) + 1):
        run = FlowRunState(execution_id=f"run-{number}", flow_id="docs", session_id="s", status=FlowRunStatus.COMPLETED)
        repo.save_run(project.db_path, run, run.model_dump_json())


def test_the_field():
    trigger = FlowConfig(id="f", name="f", steps=[], triggers=[{"knowledge": "contracts/", "pattern": "*.pdf"}]).triggers[0]
    assert (trigger.kind, trigger.spec, trigger.patterns) == ("knowledge", "contracts", ["*.pdf"])
    assert FlowConfig(id="f", name="f", steps=[], triggers=[{"knowledge": "."}]).triggers[0].spec == "."
    with pytest.raises(ValueError):
        FlowConfig(id="f", name="f", steps=[], triggers=[{"knowledge": "../outside"}])


def test_new_documents_start_runs_a_rebuild_does_not(project, started):
    trigger = write_flow(project, "  - knowledge: contracts\n    pattern: '*.pdf'\n",
                         "    inputs:\n      document: '{{ file.path }}'\n      name: '{{ file.name }}'\n"
                         "      language: '{{ file.language }}'\n")
    index(project, "contracts/old.pdf")
    service = switched_on(project, trigger)
    index(project, "contracts/2026/miller.pdf")
    index(project, "contracts/notes.txt")          # pattern
    index(project, "pricing/list.pdf")             # another folder
    index(project, "contracts/broken.pdf", error="cannot read")  # failed indexing
    look(project, trigger, service)
    assert started == [{"document": "contracts/2026/miller.pdf", "name": "miller.pdf", "language": "en"}]
    finish_runs(project, started)

    for path in ("contracts/old.pdf", "contracts/2026/miller.pdf"):  # a rebuild: same files indexed again
        index(project, path)
    look(project, trigger, service)
    assert len(started) == 1

    index(project, "contracts/old.pdf", mtime=2.0)  # changed
    look(project, trigger, service)
    assert [s["document"] for s in started] == ["contracts/2026/miller.pdf", "contracts/old.pdf"]


def test_one_after_the_other(project, started):
    trigger = write_flow(project, "  - knowledge: '.'\n")
    service = switched_on(project, trigger)
    index(project, "a.pdf")
    index(project, "b.pdf")
    look(project, trigger, service)
    assert len(started) == 1 and service._waiting[KEY] == 1
    finish_runs(project, started)
    look(project, trigger, service)
    assert [s["document"] for s in started] == ["a.pdf", "b.pdf"]


def test_fire_now_and_the_check(project, started):
    write_flow(project, "  - knowledge: contracts\n")
    empty = asyncio.run(TriggerService().fire_now(project, "docs", "knowledge"))
    assert empty.outcome == "skipped" and empty.reason == "No indexed document in 'contracts' yet."
    index(project, "contracts/a.pdf")
    index(project, "contracts/b.pdf")
    info = asyncio.run(TriggerService().fire_now(project, "docs", "knowledge"))
    assert info.outcome == "started" and info.manual and info.subject == "contracts/b.pdf"

    config = FlowConfig(id="f", name="f", steps=[], triggers=[{"knowledge": "nowhere"}])
    warnings = [p.message for p in check_flow(config, project) if (p.field or "").startswith("triggers.")]
    assert "there is no folder 'nowhere'" in warnings[0]
