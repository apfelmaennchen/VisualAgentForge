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


SUGGESTION = {
    "moves": [
        {"target_folder": "Newsletters", "reason": "newsletters", "emails": [
            {"email_id": "11", "sender": "Shop <news@shop.example>", "subject": "Autumn sale"},
            {"email_id": "12", "sender": "Blog <hi@blog.example>", "subject": "Weekly digest"}]},
        {"target_folder": "Invoices", "reason": "bills", "emails": [
            {"email_id": "13", "sender": "Power Ltd <bill@power.example>", "subject": "Invoice 9/2026"}]},
    ],
    "keep": [{"email_id": "14", "sender": "Anna Miller <anna@example.com>", "subject": "Offer"}],
}


class SortAgent(BaseStepHandler):
    async def execute(self, step, step_index, context, resolved_inputs):
        self.inputs = resolved_inputs
        return SUGGESTION


@pytest.fixture
def folders_and_moves(monkeypatch):
    from visual_agent_forge.backend.forge.tools import get_all_tools_map, ollama_tool
    from visual_agent_forge.backend.services.flows.step_handlers import tool_handler

    done: list[tuple] = []

    @ollama_tool(name="imap_list_folders")
    def imap_list_folders() -> str:
        """Test stand-in, in the real tool's format."""
        return "Folders:\n- INBOX\n- Newsletters\n- Trash (Trash)"

    @ollama_tool(name="imap_create_folder")
    def imap_create_folder(folder_name: str) -> str:
        """Test stand-in."""
        done.append(("create", folder_name))
        return f"Folder '{folder_name}' created."

    @ollama_tool(name="imap_move_email")
    def imap_move_email(email_ids: list[str], target_folder: str, source_folder: str = "INBOX") -> str:
        """Test stand-in."""
        done.append(("move", email_ids, target_folder))
        return "Moved."

    tools = {**get_all_tools_map(), "imap_list_folders": imap_list_folders,
             "imap_create_folder": imap_create_folder, "imap_move_email": imap_move_email}
    monkeypatch.setattr(tool_handler, "get_all_tools_map", lambda: tools)
    return done


@pytest.mark.parametrize("decision", ["move", "cancel"])
def test_sort_inbox_moves_only_after_the_review(project, folders_and_moves, decision):
    flow = load(project, "sort_inbox")
    executor, agent = FlowExecutorService(), SortAgent()
    executor.register_custom_handler(StepType.AGENT, agent)
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s",
                       inputs={"search_criteria": "UNSEEN", "folders": ["Newsletters", "Invoices"]})

    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.AWAITING_INPUT, run.error
    assert agent.inputs == {"search_criteria": "UNSEEN", "folders": "Newsletters, Invoices"}
    table = run.results["overview"]["table"]
    assert run.results["overview"]["count"] == 3
    assert "| Invoices *(new)* | 13 |" in table and "| Newsletters | 11 |" in table  # existing: not new
    assert "14 · Anna Miller" in table and folders_and_moves == []

    review = run.steps["review"]
    review.result, review.status = {"decision": decision, "skip": ["12"]}, StepRunStatus.COMPLETED
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error

    if decision == "move":
        # Missing folder first, then one call per folder; the skipped mail stays
        assert folders_and_moves == [
            ("create", "Invoices"),
            ("move", ["11"], "Newsletters"),
            ("move", ["13"], "Invoices"),
        ]
        assert "**Newsletters**: 1 mail" in run.output and "New folders: Invoices" in run.output
    else:
        assert folders_and_moves == [] and run.output.startswith("Nothing moved")


@pytest.fixture
def mail_out(monkeypatch):
    """A stand-in smtp_send_email; render_typst stays the real one."""
    from visual_agent_forge.backend.forge.tools import get_all_tools_map, ollama_tool
    from visual_agent_forge.backend.services.flows.step_handlers import tool_handler

    sent: list[dict] = []

    @ollama_tool(name="smtp_send_email", requires_approval=True)
    def smtp_send_email(_project, _session_id: str, to_addresses: list[str], subject: str, body: str,
                        attachments: list[str] | None = None) -> str:
        """Test stand-in; finds attachments with the real tool's path rules."""
        from visual_agent_forge.backend.forge.tools.path_resolver import resolve_input_path

        for name in attachments or []:
            resolve_input_path(_project, _session_id, name)  # raises like the real tool
        sent.append({"to": to_addresses, "subject": subject, "body": body, "attachments": attachments})
        return "Email sent."

    tools = {**get_all_tools_map(), "smtp_send_email": smtp_send_email}
    monkeypatch.setattr(tool_handler, "get_all_tools_map", lambda: tools)
    return sent


def start_inputs(flow, values):
    """The inputs as the start form hands them over (defaults, optional ones as None)."""
    from visual_agent_forge.schemas.flows import validate_form_values

    return validate_form_values(flow.inputs, values, use_defaults=True)


INVOICE_INPUTS = {
    "recipient": "Firma Kunde GmbH\nKundenstraße 7\n80331 München",
    "items": ["Beratung; 6; 95; Std.", "Reisekosten; 1; 64,50"],
    "number": "2026/017", "tax_rate": 19, "due_days": 14, "lang": "de",
}


def test_write_invoice_renders_a_pdf_without_a_model(project, mail_out, monkeypatch):
    from pathlib import Path

    import pymupdf

    monkeypatch.setattr(type(settings), "TYPST_PACKAGE_CACHE", property(lambda self: project.path / "cache"))
    flow = load(project, "write_invoice")
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="inv", inputs=start_inputs(flow, INVOICE_INPUTS))
    asyncio.run(FlowExecutorService().execute(run, flow, project))  # no agent handler needed
    assert run.status is FlowRunStatus.COMPLETED, run.error

    # 570 + 64.50 = 634.50 net, 120.56 VAT, 755.06 total
    assert run.output == "Invoice **rechnung-2026-017.pdf** created, total 755,06 EUR."
    pdf = Path(project.workbench_dir) / "inv" / "rechnung-2026-017.pdf"
    text = pymupdf.open(pdf)[0].get_text()
    assert "Firma Kunde GmbH" in text and "755,06 EUR" in text and "Anna Beispiel" in text
    assert mail_out == []  # no address: no review, no mail


def test_write_invoice_sends_after_the_review(project, mail_out, monkeypatch):
    monkeypatch.setattr(type(settings), "TYPST_PACKAGE_CACHE", property(lambda self: project.path / "cache"))
    flow = load(project, "write_invoice")
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="inv",
                       inputs=start_inputs(flow, {**INVOICE_INPUTS, "email_to": "buchhaltung@kunde.example"}))
    executor = FlowExecutorService()
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.AWAITING_INPUT, run.error
    assert "755,06 EUR" in run.results["build"]["summary"] and mail_out == []

    review = run.steps["mail.then.review"]
    review.result = {"decision": "send", "text": "Anbei die Rechnung."}
    review.status = StepRunStatus.COMPLETED
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error
    assert mail_out == [{"to": ["buchhaltung@kunde.example"], "subject": "Rechnung 2026/017",
                         "body": "Anbei die Rechnung.", "attachments": ["rechnung-2026-017.pdf"]}]


def test_write_invoice_names_a_bad_item_line(project):
    flow = load(project, "write_invoice")
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="inv",
                       inputs=start_inputs(flow, {**INVOICE_INPUTS, "items": ["Beratung; sechs; 95"]}))
    asyncio.run(FlowExecutorService().execute(run, flow, project))
    assert run.status is FlowRunStatus.FAILED and "Item line 1: 'sechs' is not a number." in run.error


class LetterAgent(BaseStepHandler):
    """What letter_writer would write: it can only use the record it gets;
    Dr. Kaya's letter fails, like a model that returns no JSON."""

    def __init__(self) -> None:
        self.records: list[str] = []

    async def execute(self, step, step_index, context, resolved_inputs):
        record = resolved_inputs["contact"]
        self.records.append(record)
        if "Kaya" in record:
            raise RuntimeError("no JSON in the answer")
        name = next(line.split(": ", 1)[1] for line in record.splitlines() if line.startswith("name: "))
        order = next((line.split(": ", 1)[1] for line in record.splitlines() if line.startswith("last_order: ")), "")
        return {"salutation": f"Guten Tag {name},", "body": f"danke für *{order}*.\n\nWir laden Sie ein."}


def test_serial_letters_write_check_render_send(project, mail_out, monkeypatch):
    from pathlib import Path

    import pymupdf

    monkeypatch.setattr(type(settings), "TYPST_PACKAGE_CACHE", property(lambda self: project.path / "cache"))
    flow = load(project, "serial_letters")
    executor, agent = FlowExecutorService(), LetterAgent()
    executor.register_custom_handler(StepType.AGENT, agent)
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="letters",
                       inputs=start_inputs(flow, {"send": True}))  # the example list, the defaults

    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.AWAITING_INPUT, run.error
    # One record per call, never the list; the e-mail address stays out of it
    assert len(agent.records) == 4 and all(r.count("name: ") == 1 for r in agent.records)
    assert "Schulz Gartenbau" in agent.records[0] and "@" not in agent.records[0]
    overview = run.results["overview"]
    assert overview["count"] == 3 and "_No letter: " in overview["text"] and "Bewässerungsanlage" in overview["text"]

    review = run.steps["review"]
    review.result, review.status = {"decision": "create", "skip": ["4"]}, StepRunStatus.COMPLETED
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error

    folder = Path(project.workbench_dir) / "letters"
    pdfs = sorted(p.name for p in folder.rglob("*.pdf"))  # one subfolder per loop pass
    assert pdfs == ["brief-01-frau-petra-schulz.pdf", "brief-02-herr-jonas-weber.pdf"]  # Kaya failed, Nowak skipped
    text = pymupdf.open(next(folder.rglob(pdfs[0])))[0].get_text()
    assert "Schulz Gartenbau" in text and "Lindenallee 4" in text and "Bewässerungsanlage" in text
    # Mail only where the list has an address (Weber has none)
    assert [(m["to"], m["attachments"]) for m in mail_out] == [(["petra.schulz@example.com"], ["brief-01-frau-petra-schulz.pdf"])]
    assert run.output.startswith("2 of 4 letters created: Frau Petra Schulz, Herr Jonas Weber.")


def test_serial_letters_refuse_files_outside_knowledge(project):
    flow = load(project, "serial_letters")
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="letters",
                       inputs=start_inputs(flow, {"contacts": "../.env"}))
    asyncio.run(FlowExecutorService().execute(run, flow, project))
    assert run.status is FlowRunStatus.FAILED and "is not a file in knowledge/" in run.error
