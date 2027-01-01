"""*Summarize a document* on a book: when the part summaries are more than
one overview call can take, they are combined in groups first (Keet's book
gave 43,000 tokens of them and the overview failed at a 32k context); a
shorter document still gets one overview call and nothing else."""

import asyncio

from test_template_flows import SummaryAgent, load, project, start_inputs  # noqa: F401
from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.models import ChunkModel
from visual_agent_forge.backend.services.flows.flow_executor_service import FlowExecutorService
from visual_agent_forge.schemas.flow_runs import FlowRunState, FlowRunStatus
from visual_agent_forge.schemas.flows import StepType


class LongSummaries(SummaryAgent):
    """Part summaries of 3,000 characters each."""

    async def execute(self, step, step_index, context, resolved_inputs):
        self.calls.append(resolved_inputs)
        if step.task_id == "summarize_section":
            return f"{resolved_inputs['section']}: " + "x" * 3000
        return f"Overview of {resolved_inputs['document']}."


def _run(project, agent):  # noqa: F811
    with get_session_by_path(project.db_path) as db:
        for index, header in enumerate(["A", "B", "C", "D", "E", "F", "G", "H"]):
            db.add(ChunkModel(file_path="book.md", chunk_index=index, header_path=header, content=f"Text {index}."))
        db.commit()
    flow = load(project, "summarize_document")
    executor = FlowExecutorService()
    executor.register_custom_handler(StepType.AGENT, agent)
    # Two chunks a part: four parts; one overview call takes 4 × 2 × 260 tokens (7,280 characters)
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s",
                       inputs=start_inputs(flow, {"file": "book.md", "focus": "x", "portion": 2}))
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error
    return run


def test_a_long_document_is_combined_in_groups_first(project):  # noqa: F811
    agent = LongSummaries()
    run = _run(project, agent)
    combines = [c for c in agent.calls if "summaries" in c]
    assert [c["document"] for c in combines] == ["book.md (parts 1–2 of 4)", "book.md (parts 3–4 of 4)", "book.md"]
    assert all(len(c["summaries"]) <= 7280 for c in combines)
    final = combines[-1]["summaries"]
    assert final == ("## Parts 1–2 of 4\n\nOverview of book.md (parts 1–2 of 4).\n\n"
                     "## Parts 3–4 of 4\n\nOverview of book.md (parts 3–4 of 4).")
    # The report still has every part summary
    assert run.results["report"].count("x" * 3000) == 4


def test_a_shorter_document_gets_one_overview_call(project):  # noqa: F811
    agent = SummaryAgent()
    run = _run(project, agent)
    assert run.results["groups"] == [] and run.results["stage"] == []
    assert [c["document"] for c in agent.calls if "summaries" in c] == ["book.md"]
