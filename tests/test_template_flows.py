"""The template's example flows: they pass the consistency check, and the
weekend trip flow runs end to end (a stand-in for the agent, real scripts):
loop, ranking script, review step, condition."""

import asyncio
import shutil

import pytest

from flow_helpers import make_project
from visual_agent_forge.backend.services.flows.flow_check_service import check_flow
from visual_agent_forge.backend.services.flows.flow_executor_service import FlowExecutorService
from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderService
from visual_agent_forge.backend.services.flows.step_handlers import BaseStepHandler
from visual_agent_forge.config import settings
from visual_agent_forge.schemas.flow_runs import FlowRunState, FlowRunStatus, StepRunStatus
from visual_agent_forge.schemas.flows import StepType

CHECKED = {
    "Lübeck": {"weather": "Sat sunny, Sun cloudy", "rain_probability": 10, "max_temp_c": 22,
               "distance_km": 67, "travel_minutes": 55, "highlight": "Hanseatic old town."},
    "Bremen": {"weather": "Rain both days", "rain_probability": 80, "max_temp_c": 16,
               "distance_km": 125, "travel_minutes": 85, "highlight": "Town musicians."},
}


class TripAgent(BaseStepHandler):
    """What trip_planner would answer, without a model."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    async def execute(self, step, step_index, context, resolved_inputs):
        self.calls.append((context.path_for(step.id), resolved_inputs))
        if step.task_id == "check_destination":
            place = resolved_inputs["destination"]
            if place not in CHECKED:
                raise RuntimeError(f"no route to {place}")
            return {"destination": place, **CHECKED[place]}
        return f"# {resolved_inputs['destination']} on {resolved_inputs['date']}\n\n{resolved_inputs['style']}"


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    shutil.copytree(settings.TEMPLATES_DIR, root)
    return make_project(root)


def load(project, name):
    path = project.flows_dir / f"{name}.md"
    return FlowLoaderService().load_flow_from_text(path.read_text(encoding="utf-8"), name)


def test_every_template_flow_passes_the_check(project):
    for path in sorted(project.flows_dir.glob("*.md")):
        problems = [p.message for p in check_flow(load(project, path.stem), project)]
        assert not problems, f"{path.name}: {problems}"


@pytest.mark.parametrize("choice, branch", [("Lübeck", "else.fine_day"), ("bremen", "then.rainy_day")])
def test_weekend_trip_runs_end_to_end(project, choice, branch):
    flow = load(project, "weekend_trip")
    executor, agent = FlowExecutorService(), TripAgent()
    executor.register_custom_handler(StepType.AGENT, agent)
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s", inputs={
        "home": "Hamburg", "destinations": ["Lübeck", "Bremen", "Atlantis"], "travel_mode": "driving"})

    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.AWAITING_INPUT, run.error
    weekend = run.results["weekend"]
    ranking = run.results["ranking"]
    assert ranking["best"] == "Lübeck" and [o["destination"] for o in ranking["ranked"]] == ["Lübeck", "Bremen"]
    assert "| 1 | **Lübeck** | ☀️" in ranking["table"] and "🌧️" in ranking["table"]
    assert "Could not be checked: Atlantis" in ranking["table"]  # on_error: collect
    assert agent.calls[0][1]["saturday"] == weekend["saturday"]

    review = run.steps["choose"]
    review.result, review.status = {"destination": choice, "wishes": ""}, StepRunStatus.COMPLETED
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error
    assert run.steps[f"plan.{branch}"].status is StepRunStatus.COMPLETED
    plan_inputs = agent.calls[-1][1]
    assert plan_inputs["wishes"] == "none" and plan_inputs["travel"].startswith("about ")
    assert ("rainy day" in plan_inputs["style"]) == branch.endswith("rainy_day")


class SummaryAgent(BaseStepHandler):
    """What text_summarizer would answer: a line naming what it was given."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def execute(self, step, step_index, context, resolved_inputs):
        self.calls.append(resolved_inputs)
        if step.task_id == "summarize_section":
            return f"- {resolved_inputs['section']}: {resolved_inputs['text'].count('## ')} heading(s)"
        return "In short: a test document."


def test_summarize_document_reads_every_part(project):
    from visual_agent_forge.backend.core.database import get_session_by_path
    from visual_agent_forge.backend.models import ChunkModel

    with get_session_by_path(project.db_path) as db:
        for index, header in enumerate(["Intro", "Terms", "Terms", "Terms", "Prices", "Contact"]):
            db.add(ChunkModel(file_path="contracts/terms.md", chunk_index=index, header_path=header,
                              content=f"Text {index} of {header}."))
        db.add(ChunkModel(file_path="other.md", chunk_index=0, header_path="Other", content="Elsewhere."))
        db.commit()

    flow = load(project, "summarize_document")
    executor, agent = FlowExecutorService(), SummaryAgent()
    executor.register_custom_handler(StepType.AGENT, agent)
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s",
                       inputs={"file": "contracts/terms.md", "focus": "the main points", "portion": 2})
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error

    titles = [w["title"] for w in run.results["plan"]["windows"]]
    assert titles == ["Intro", "Terms (part 1/2)", "Terms (part 2/2)", "Prices & Contact"]
    sections = [c["section"] for c in agent.calls if "section" in c]
    assert sections == titles  # every part read, in order
    report = run.results["report"]
    assert report.startswith("# contracts/terms.md\n\nIn short: a test document.")
    assert "## Prices & Contact\n\n- Prices & Contact: 2 heading(s)" in report and "Elsewhere" not in report


def test_summarize_document_says_when_the_file_is_not_indexed(project):
    flow = load(project, "summarize_document")
    executor = FlowExecutorService()
    executor.register_custom_handler(StepType.AGENT, SummaryAgent())
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s",
                       inputs={"file": "missing.pdf", "focus": "x", "portion": 12})
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.FAILED and "Step 'plan' failed" in run.error
    assert "index the file in Knowledge first" in run.error


DRAFT = {"email_id": "4711", "sender": "Anna Miller <anna@example.com>", "to": ["anna@example.com"],
         "subject": "Re: Offer", "body": "Dear Anna, thank you, confirmed.", "summary": "Asks to confirm the offer."}


class MailAgent(BaseStepHandler):
    """What email_manager would draft, without a model or a mailbox."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def execute(self, step, step_index, context, resolved_inputs):
        self.calls.append(resolved_inputs)
        return dict(DRAFT)


@pytest.fixture
def mailbox(monkeypatch):
    """Stand-ins for the two mail tools (same names and approval rules);
    the step goes through the ToolExecutor as with the real ones."""
    from visual_agent_forge.backend.forge.tools import get_all_tools_map, ollama_tool
    from visual_agent_forge.backend.services.flows.step_handlers import tool_handler

    done: list[tuple] = []

    @ollama_tool(name="smtp_send_email", requires_approval=True)
    def smtp_send_email(to_addresses: list[str], subject: str, body: str) -> str:
        """Test stand-in."""
        done.append(("sent", to_addresses, subject, body))
        return "Email sent."

    @ollama_tool(name="imap_set_flags")
    def imap_set_flags(email_ids: list[str], flag: str, action: str = "add") -> str:
        """Test stand-in."""
        done.append(("flag", email_ids, flag, action))
        return "Flag set."

    tools = {**get_all_tools_map(), "smtp_send_email": smtp_send_email, "imap_set_flags": imap_set_flags}
    monkeypatch.setattr(tool_handler, "get_all_tools_map", lambda: tools)
    return done


@pytest.mark.parametrize("decision", ["send", "discard"])
def test_answer_email_sends_only_what_the_person_approved(project, mailbox, decision):
    flow = load(project, "answer_email")
    executor, agent = FlowExecutorService(), MailAgent()
    executor.register_custom_handler(StepType.AGENT, agent)
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s",
                       inputs={"email": 'FROM "anna@example.com"', "intent": "Confirm the offer."})

    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.AWAITING_INPUT, run.error
    assert agent.calls == [{"email": 'FROM "anna@example.com"', "intent": "Confirm the offer."}]
    assert mailbox == []  # nothing happens before the review

    review = run.steps["review"]
    review.result = {"decision": decision, "to": ["anna@example.com", "ben@example.com"],
                     "subject": "Re: Offer", "body": "Dear Anna, confirmed. Best, Stefan"}
    review.status = StepRunStatus.COMPLETED
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error

    if decision == "send":
        # The edited text is sent, not the draft; then the original is flagged
        assert mailbox == [
            ("sent", ["anna@example.com", "ben@example.com"], "Re: Offer", "Dear Anna, confirmed. Best, Stefan"),
            ("flag", ["4711"], "\\Answered", "add"),
        ]
        assert run.output == "Sent 'Re: Offer' to anna@example.com, ben@example.com; the email is marked as answered."
    else:
        assert mailbox == [] and run.output == "Not sent: the draft was discarded."
