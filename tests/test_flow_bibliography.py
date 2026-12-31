"""The template flow *Bibliography*: the first chunks of each indexed
document go to an agent (a stand-in here) for authors, year and title; the
URL and the day come from the index, never from the model; files it cannot
read and documents that fail are named. Duplicates and documents not
identified go to a review, where the ticked ones are deleted."""

import asyncio
from pathlib import Path

from test_template_flows import answer_review, load, project, start_inputs  # noqa: F401
from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.models.knowledge import ChunkModel, KnowledgeFile
from visual_agent_forge.backend.services.flows.flow_executor_service import FlowExecutorService
from visual_agent_forge.backend.services.flows.step_handlers import BaseStepHandler
from visual_agent_forge.backend.services.knowledge import placeholders, sources
from visual_agent_forge.schemas.flow_runs import FlowRunState, FlowRunStatus
from visual_agent_forge.schemas.flows import StepType

ENTRIES = {
    "papers/ontology.pdf": {"authors": ["Jérôme Euzenat", "Pavel Shvaiko"], "year": "2012",
                            "title": "Ontology Matching: State of the Art and Future Challenges",
                            "published_in": "IEEE Transactions on Knowledge and Data Engineering",
                            "doi": "https://doi.org/10.1109/TKDE.2011.253", "kind": "paper"},
    "papers/notes.md": {"authors": [], "year": None, "title": None, "published_in": None, "doi": None,
                        "kind": "other"},
    # The arXiv copy of the paper above, uploaded by hand under another name
    "papers/a_1201.4089v2.pdf": {"authors": ["J. Euzenat"], "year": "2012", "title": "Ontology matching",
                                 "published_in": None, "doi": None, "kind": "paper"},
    # Its name promises one work, its first pages are another's
    "papers/The_Basic_Formal_Ontology_BFO.pdf": {"authors": ["A. Author"], "year": "2019",
                                                 "title": "Urban and Regional Innovation Research",
                                                 "published_in": None, "doi": None, "kind": "paper"},
}


class EntryAgent(BaseStepHandler):
    """What data_extractor would take from the first chunks, without a model."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def execute(self, step, step_index, context, resolved_inputs):
        self.calls.append(resolved_inputs)
        if resolved_inputs["file"] == "papers/broken.pdf":
            raise RuntimeError("the model answered no JSON")
        return dict(ENTRIES[resolved_inputs["file"]])


def _knowledge(project, more=()):  # noqa: F811
    base = Path(project.knowledge_dir)
    for rel in ("papers/ontology.pdf", "papers/notes.md", "papers/broken.pdf", "papers/draft.md", "other.md", *more):
        (base / rel).parent.mkdir(parents=True, exist_ok=True)
        (base / rel).write_bytes(b"x")
    db = get_session_by_path(project.db_path)
    for rel, chunks in (("papers/ontology.pdf", ["Root", "Ontology Matching > Abstract", "Ontology Matching > Intro",
                                                 "Ontology Matching > Related work"]),
                        ("papers/notes.md", ["Reading notes"]), ("papers/broken.pdf", ["Root"]),
                        ("other.md", ["Other"]), *((rel, ["Root"]) for rel in more)):
        db.add(KnowledgeFile(file_path=rel, chunks=len(chunks)))
        db.add_all([ChunkModel(file_path=rel, chunk_index=i, header_path=h, content=f"{rel} chunk {i}")
                    for i, h in enumerate(chunks)])
    db.commit()
    db.close()
    sources.remember(project, "papers/ontology.pdf", "https://arxiv.org/pdf/1201.4089v3.pdf")
    # Sources a flow could not load, one in the folder and one elsewhere
    placeholders.note(project, "https://pub.example/walled.pdf", "papers", "A paywalled paper", "403")
    placeholders.note(project, "https://pub.example/other.pdf", "elsewhere", None, "403")


def test_bibliography_lists_each_document_with_its_source(project):  # noqa: F811
    _knowledge(project)
    flow = load(project, "bibliography")
    executor, agent = FlowExecutorService(), EntryAgent()
    executor.register_custom_handler(StepType.AGENT, agent)
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s",
                       inputs=start_inputs(flow, {"folder": "knowledge/papers", "start": 2}))
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.AWAITING_INPUT, run.error
    # Nothing is a duplicate here: nothing ticked, three files to check
    ask = run.steps["checked.then.ask"].request["form"][0]
    assert ask["default"] == [] and [i["value"] for i in ask["items"]] == [
        "papers/broken.pdf", "papers/draft.md", "papers/notes.md"]
    assert "⚠ not read: the model answered no JSON" in ask["items"][0]["label"]
    assert "⚠ not read: not_indexed" in ask["items"][1]["label"]
    assert "⚠ no title found in the text" in ask["items"][2]["label"]
    # Nothing ticked passes the form's check (it was required: "Delete is required")
    from visual_agent_forge.schemas.forms import FormField, validate_form_values
    form = [FormField.model_validate(f) for f in run.steps["checked.then.ask"].request["form"]]
    assert validate_form_values(form, {"delete": []}) == {"delete": []}
    answer_review(executor, run, flow, project, "checked.then.ask", {"delete": []})

    # Only the folder's indexed files, each read from its first chunks only
    assert sorted(c["file"] for c in agent.calls) == ["papers/broken.pdf", "papers/notes.md", "papers/ontology.pdf"]
    paper = next(c for c in agent.calls if c["file"] == "papers/ontology.pdf")
    assert "chunk 1" in paper["text"] and "chunk 3" not in paper["text"]
    assert paper["heading"] == "Ontology Matching"

    report = run.results["report"]
    lines = report.splitlines()
    assert lines[0] == "# Sources in knowledge/papers"
    # Sorted by the first author; the URL and its day from the index
    entry = next(line for line in lines if "Euzenat" in line)
    assert entry.startswith("- Jérôme Euzenat & Pavel Shvaiko (2012). *Ontology Matching: State of the Art and "
                            "Future Challenges*. IEEE Transactions on Knowledge and Data Engineering. "
                            "https://doi.org/10.1109/TKDE.2011.253 https://arxiv.org/pdf/1201.4089v3.pdf, retrieved ")
    assert entry.endswith("`papers/ontology.pdf`")
    # Nothing found: the first heading, marked, no made-up year
    assert "- (n.d.). *Reading notes (no title found in the text)*. `papers/notes.md` ⚠ no title found in the text" \
        in lines
    assert "⚠" not in entry and "## Removed" not in report
    assert "## Not read" in report and "- `papers/draft.md` (not_indexed)" in lines
    assert "- A paywalled paper: https://pub.example/walled.pdf (not loaded, waiting for its file)" in lines
    assert "other.pdf" not in report
    assert "## Failed" in report and "`papers/broken.pdf`" in report and "other.md" not in report


def test_the_review_deletes_the_ticked_duplicate_and_flags_the_rest(project):  # noqa: F811
    more = ("papers/a_1201.4089v2.pdf", "papers/The_Basic_Formal_Ontology_BFO.pdf")
    _knowledge(project, more)
    flow = load(project, "bibliography")
    executor = FlowExecutorService()
    executor.register_custom_handler(StepType.AGENT, EntryAgent())
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s",
                       inputs=start_inputs(flow, {"folder": "papers"}))
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.AWAITING_INPUT, run.error
    ask = run.steps["checked.then.ask"].request
    # The review, not the condition around it (which waits too): Trico's note names it
    from visual_agent_forge.backend.services.flows import flow_report
    path, message = flow_report.waiting_review(run)
    assert path == "checked.then.ask" and message.startswith("6 files of 6 to check")
    items = {i["value"]: i["label"] for i in ask["form"][0]["items"]}
    # The arXiv number joins them; the one with the URL stays, the copy is ticked
    assert ask["form"][0]["default"] == ["papers/a_1201.4089v2.pdf"]
    assert list(items)[:2] == ["papers/a_1201.4089v2.pdf", "papers/ontology.pdf"]
    assert "⚠ duplicate of papers/ontology.pdf" in items["papers/a_1201.4089v2.pdf"]
    assert "duplicates: papers/a_1201.4089v2.pdf (this one stays)" in items["papers/ontology.pdf"]
    assert "[https://arxiv.org/pdf/1201.4089v3.pdf](https://arxiv.org/pdf/1201.4089v3.pdf)" in items[
        "papers/ontology.pdf"]
    assert "does not fit the file name" in items["papers/The_Basic_Formal_Ontology_BFO.pdf"]
    assert "not read: 2, duplicate to drop: 1, title does not fit the file name: 1, no title found in the text: 1" \
        in ask["message"]

    answer_review(executor, run, flow, project, "checked.then.ask", {"delete": ["papers/a_1201.4089v2.pdf"]})
    base = Path(project.knowledge_dir)
    assert not (base / "papers" / "a_1201.4089v2.pdf").exists() and (base / "papers" / "ontology.pdf").exists()
    db = get_session_by_path(project.db_path)
    assert db.query(ChunkModel).filter(ChunkModel.file_path == "papers/a_1201.4089v2.pdf").count() == 0
    db.close()
    report = run.results["report"]
    assert "a_1201.4089v2.pdf` ⚠" not in report and "J. Euzenat" not in report
    # Its copy deleted, the kept paper is no duplicate any more
    assert next(line for line in report.splitlines() if "Euzenat & Pavel" in line).endswith("`papers/ontology.pdf`")
    assert "## Removed\n\n- `papers/a_1201.4089v2.pdf`: duplicate of papers/ontology.pdf" in report
    assert "`papers/The_Basic_Formal_Ontology_BFO.pdf` ⚠ title 'Urban and Regional Innovation Research' does not " \
           "fit the file name" in report


def test_nothing_to_check_asks_nothing(project):  # noqa: F811
    base = Path(project.knowledge_dir) / "papers"
    base.mkdir(parents=True)
    (base / "ontology.pdf").write_bytes(b"x")
    db = get_session_by_path(project.db_path)
    db.add(KnowledgeFile(file_path="papers/ontology.pdf", chunks=1))
    db.add(ChunkModel(file_path="papers/ontology.pdf", chunk_index=0, header_path="Root", content="text"))
    db.commit()
    db.close()
    flow = load(project, "bibliography")
    executor = FlowExecutorService()
    executor.register_custom_handler(StepType.AGENT, EntryAgent())
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s",
                       inputs=start_inputs(flow, {"folder": "papers"}))
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error
    assert "⚠" not in run.results["report"] and "Euzenat" in run.results["report"]


def test_bibtex_is_written_and_typst_cites_from_it(project, tmp_path):  # noqa: F811
    import typst

    more = ("papers/a_1201.4089v2.pdf", "papers/The_Basic_Formal_Ontology_BFO.pdf")
    _knowledge(project, more)
    ENTRIES["papers/The_Basic_Formal_Ontology_BFO.pdf"]["title"] = "Urban & Regional {Innovation} 100% Research_2"
    try:
        flow = load(project, "bibliography")
        executor = FlowExecutorService()
        executor.register_custom_handler(StepType.AGENT, EntryAgent())
        run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s",
                           inputs=start_inputs(flow, {"folder": "knowledge/papers", "bibtex": True}))
        asyncio.run(executor.execute(run, flow, project))
        answer_review(executor, run, flow, project, "checked.then.ask", {"delete": ["papers/a_1201.4089v2.pdf"]})
    finally:
        ENTRIES["papers/The_Basic_Formal_Ontology_BFO.pdf"]["title"] = "Urban and Regional Innovation Research"
    saved = run.results["bib"]["path"]
    assert saved.endswith("/bibliography-papers.bib") and f"As BibTeX: `{saved}`" in run.results["report"]
    bib = (Path(project.path) / saved).read_text(encoding="utf-8")
    assert bib.startswith("@misc{author2019urban,")
    assert bib.split("\n\n")[1].startswith(
        "@article{euzenat2012ontology,\n  author = {Jérôme Euzenat and Pavel Shvaiko},\n  title = {{Ontology Matching: State of the Art and Future Challenges}},\n  year = {2012},\n"
                          "  journal = {IEEE Transactions on Knowledge and Data Engineering},\n"
                          "  doi = {10.1109/TKDE.2011.253},\n  url = {https://arxiv.org/pdf/1201.4089v3.pdf},\n"
                          "  urldate = {")
    assert "a\\_1201" not in bib and "a_1201" not in bib  # deleted, and no longer a duplicate of the kept one
    assert r"title = {{Urban \& Regional \{Innovation\} 100\% Research\_2}}" in bib
    assert "check: title 'Urban" in bib  # kept after the review: the reason goes along
    assert "@misc{readingnotes" not in bib and "@misc{notesmd," in bib  # nothing identifying: the file name
    assert bib.count("@") == 3 and "broken" not in bib.replace("file: papers/broken", "")

    # Typst reads it (its own BibTeX parser) and cites from it
    (tmp_path / "refs.bib").write_text(bib, encoding="utf-8")
    (tmp_path / "main.typ").write_text('@euzenat2012ontology\n#bibliography("refs.bib")\n', encoding="utf-8")
    pdf = typst.compile(str(tmp_path / "main.typ"), root=str(tmp_path))
    assert pdf.startswith(b"%PDF")


def test_kept_files_are_marked_and_checked_data_is_taken_as_it_is(project):  # noqa: F811
    """The review marks what is kept 'needs attention' in Knowledge › Files;
    the data a person saves there is taken without reading the document."""
    from visual_agent_forge.backend.services.knowledge import file_metadata, knowledge_status
    from visual_agent_forge.schemas.knowledge import SaveMetadataRequest

    _knowledge(project)
    flow = load(project, "bibliography")

    def run_once(name):
        executor, agent = FlowExecutorService(), EntryAgent()
        executor.register_custom_handler(StepType.AGENT, agent)
        run = FlowRunState(execution_id=name, flow_id=flow.id, session_id=name,
                           inputs=start_inputs(flow, {"folder": "papers"}))
        asyncio.run(executor.execute(run, flow, project))
        if run.status is FlowRunStatus.AWAITING_INPUT:
            answer_review(executor, run, flow, project, "checked.then.ask", {"delete": []})
        assert run.status is FlowRunStatus.COMPLETED, run.error
        return run, agent

    run, _ = run_once("r1")
    meta = {f.path: f.metadata for f in knowledge_status.all_file_statuses(project) if f.metadata}
    assert {p: m.attention for p, m in meta.items() if m.attention} == {
        "papers/broken.pdf": "not read: the model answered no JSON",
        "papers/draft.md": "not read: not_indexed", "papers/notes.md": "no title found in the text"}
    # What was read is kept for every file read, for the dialog to start from
    paper = meta["papers/ontology.pdf"]
    assert (paper.title, paper.authors, paper.year, paper.doi, paper.edited) == (
        "Ontology Matching: State of the Art and Future Challenges", ["Jérôme Euzenat", "Pavel Shvaiko"],
        "2012", "10.1109/TKDE.2011.253", False)

    # The person reads notes.md's chunks and saves its data: the mark ends
    saved = file_metadata.save(project, SaveMetadataRequest(
        path="papers/notes.md", title="Reading notes on ontology matching", authors=["Ann Lee", " "],
        year="2024", kind="other", url="https://notes.example/matching"))
    assert saved.edited and saved.attention is None and saved.authors == ["Ann Lee"]
    assert sources.known(project, "https://notes.example/matching") == "papers/notes.md"

    run, agent = run_once("r2")
    assert "papers/notes.md" not in [c["file"] for c in agent.calls]  # not read again
    assert ("- Ann Lee (2024). *Reading notes on ontology matching*. https://notes.example/matching, retrieved "
            in run.results["report"])
    assert "no title found" not in run.results["report"]
    meta = {f.path: f.metadata for f in knowledge_status.all_file_statuses(project) if f.metadata}
    assert meta["papers/notes.md"].attention is None and meta["papers/broken.pdf"].attention
    # The person's data is not replaced by the run's reading
    assert (meta["papers/notes.md"].title, meta["papers/notes.md"].edited) == (
        "Reading notes on ontology matching", True)

    # Moved, the data goes along; deleted, it goes
    knowledge_status.move_file(project, "papers/notes.md", "")
    db = get_session_by_path(project.db_path)
    assert "notes.md" in file_metadata.of(db) and "papers/notes.md" not in file_metadata.of(db)
    db.close()
    knowledge_status.delete_file(project, "notes.md")
    db = get_session_by_path(project.db_path)
    assert "notes.md" not in file_metadata.of(db)
    db.close()


def test_a_run_from_before_merged_restarts_at_it_without_reading_again(project):  # noqa: F811
    """A run waiting at its review when 'to_read' and 'merged' were added to
    the flow: restarted at 'merged', the model's entries of that run are
    used, no document is read again."""
    from visual_agent_forge.frontend.components.flow_ui.flow_ui import inserted_steps

    _knowledge(project)
    flow = load(project, "bibliography")
    executor, agent = FlowExecutorService(), EntryAgent()
    executor.register_custom_handler(StepType.AGENT, agent)
    run = FlowRunState(execution_id="old", flow_id=flow.id, session_id="old",
                       inputs=start_inputs(flow, {"folder": "papers"}))
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.AWAITING_INPUT, run.error
    # As the older flow left it: no to_read, no merged, waiting at the review
    ids = [s.id for s in flow.steps]
    for step in ("to_read", "merged"):
        run.results.pop(step)
        del run.steps[step]
    assert inserted_steps(ids, run.steps) == {"to_read", "merged"}
    assert inserted_steps(ids, {"list": 1}) == set()  # not reached yet: no restart there
    calls = len(agent.calls)
    run.top_level_steps = ids
    run.purge_from(ids.index("merged"))
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.AWAITING_INPUT, run.error
    answer_review(executor, run, flow, project, "checked.then.ask", {"delete": []})
    assert run.status is FlowRunStatus.COMPLETED, run.error
    assert len(agent.calls) == calls and "Euzenat" in run.results["report"]
