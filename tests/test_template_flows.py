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
from visual_agent_forge.backend.services.flows.flow_files import take_files
from visual_agent_forge.config import settings
from visual_agent_forge.schemas.flow_runs import FlowRunState, FlowRunStatus, StepRunStatus
from visual_agent_forge.schemas.flows import StepType
from visual_agent_forge.schemas.forms import validate_form_values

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
    # By id: the file may sit in a sub-folder of flows/
    path = FlowLoaderService().find_flow_file(project.path, name)
    return FlowLoaderService().load_flow_from_text(path.read_text(encoding="utf-8"), name)


def test_every_template_flow_passes_the_check(project):
    for path in sorted(project.flows_dir.rglob("*.md")):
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
                       inputs=start_inputs(flow, {"file": "contracts/terms.md", "focus": "the main points",
                                                  "portion": 2}))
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
                       inputs=start_inputs(flow, {"file": "missing.pdf", "focus": "x", "portion": 12}))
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


class Answers(BaseStepHandler):
    """A stand-in for the model: answers per task, records what it got; a
    callable answer sees the inputs (and may raise, like a model that
    returns no JSON)."""

    def __init__(self, **answers) -> None:
        self.answers = answers
        self.calls: list[tuple[str, dict]] = []

    async def execute(self, step, step_index, context, resolved_inputs):
        self.calls.append((step.task_id, resolved_inputs))
        answer = self.answers[step.task_id]
        return answer(resolved_inputs) if callable(answer) else answer


def stand_ins(monkeypatch, **tools):
    """Mail tools replaced by stand-ins under their real names (render_typst
    stays real); attachments are resolved with the real path rules."""
    from visual_agent_forge.backend.forge.tools import get_all_tools_map
    from visual_agent_forge.backend.services.flows.step_handlers import tool_handler

    registry = {**get_all_tools_map(), **tools}
    monkeypatch.setattr(tool_handler, "get_all_tools_map", lambda: registry)


@pytest.fixture
def mail(monkeypatch, project):
    from visual_agent_forge.backend.forge.tools import ollama_tool
    from visual_agent_forge.backend.forge.tools.path_resolver import resolve_input_path

    done: list[tuple] = []

    @ollama_tool(name="imap_list_folders")
    def imap_list_folders() -> list:
        """Test stand-in, in the real tool's format."""
        return {"folders": [{"name": "INBOX", "special": ""}, {"name": "Newsletters", "special": ""},
                            {"name": "Trash", "special": "Trash"}]}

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

    @ollama_tool(name="smtp_send_email", requires_approval=True)
    def smtp_send_email(_project, _session_id: str, to_addresses: list[str], subject: str, body: str,
                        attachments: list[str] | None = None) -> str:
        """Test stand-in; finds attachments with the real tool's path rules."""
        for name in attachments or []:
            resolve_input_path(_project, _session_id, name)
        done.append(("send", to_addresses, subject, body, attachments))
        return "Email sent."

    stand_ins(monkeypatch, imap_list_folders=imap_list_folders, imap_create_folder=imap_create_folder,
              imap_move_email=imap_move_email, smtp_send_email=smtp_send_email)
    monkeypatch.setattr(type(settings), "TYPST_PACKAGE_CACHE", property(lambda self: project.path / "cache"))
    return done


def start_inputs(flow, values):
    """The inputs as the start form hands them over (defaults, optional ones as None)."""
    from visual_agent_forge.schemas.forms import validate_form_values

    return validate_form_values(flow.inputs, values, use_defaults=True)


def answer_review(executor, run, flow, project, path, answer):
    review = run.steps[path]
    review.result, review.status = answer, StepRunStatus.COMPLETED
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error


def no_python(project, name):
    return "```python" not in (project.flows_dir / f"{name}.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("decision", ["move", "cancel"])
def test_sort_inbox_moves_only_after_the_review(project, mail, decision):
    assert no_python(project, "sort_inbox")
    flow = load(project, "sort_inbox")
    executor, agent = FlowExecutorService(), Answers(sort_suggestions=SUGGESTION)
    executor.register_custom_handler(StepType.AGENT, agent)
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s",
                       inputs=start_inputs(flow, {"folders": ["Newsletters", "Invoices"]}))
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.AWAITING_INPUT, run.error
    assert agent.calls[0][1]["folders"] == "Newsletters, Invoices" and mail == []
    assert run.steps["review"].request["show"] == SUGGESTION  # shown as it is (readable in the UI)

    answer_review(executor, run, flow, project, "review", {"decision": decision, "skip": ["12"]})
    if decision == "move":
        # The new folder first, then one move per folder; the skipped mail stays
        assert mail == [("move", ["11"], "Newsletters"), ("create", "Invoices"), ("move", ["13"], "Invoices")]
    else:
        assert mail == []


ITEMS = {"items": [{"description": "Beratung", "quantity": 6, "unit": "Std.", "price": 95},
                   {"description": "Reisekosten", "quantity": 1, "price": 64.5}]}
INVOICE_INPUTS = {
    "recipient": "Customer Ltd\n7 Client Road\n80331 Munich",
    "items": "6h consulting at 95 €\ntravel costs flat 64.50", "number": "2026/017",
}


@pytest.mark.parametrize("decision", ["create", "send", "cancel"])
def test_write_invoice(project, mail, decision):
    from pathlib import Path

    import pymupdf

    assert no_python(project, "write_invoice")
    flow = load(project, "write_invoice")
    executor, agent = FlowExecutorService(), Answers(invoice_items=ITEMS)
    executor.register_custom_handler(StepType.AGENT, agent)
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="inv",
                       inputs=start_inputs(flow, {**INVOICE_INPUTS, "email_to": "accounts@customer.example"}))
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.AWAITING_INPUT, run.error
    assert agent.calls == [("invoice_items", {"text": INVOICE_INPUTS["items"]})]
    assert "Customer Ltd" in run.steps["review"].request["message"]

    answer_review(executor, run, flow, project, "review", {"decision": decision})
    pdf = Path(project.workbench_dir) / "inv" / "invoice-2026-017.pdf"
    if decision == "cancel":
        assert not pdf.exists() and mail == []
        return
    # 570 + 64.50 = 634.50 net, 120.56 VAT, 755.06 total; dates and bank from the template
    text = pymupdf.open(pdf)[0].get_text()
    assert "755.06 EUR" in text and "7 Client Road" in text and "IBAN DE02" in text and "Due" in text
    sent = [m for m in mail if m[0] == "send"]
    if decision == "create":
        # The skipped mail branch at the end does not blank out the result
        assert run.output["files"] == ["invoice-2026-017.pdf"], run.output
    if decision == "send":
        assert sent == [("send", ["accounts@customer.example"], "Invoice 2026/017",
                         "Hello,\n\nplease find attached my invoice 2026/017.\n\nAnna Example",
                         ["invoice-2026-017.pdf"])]
    else:
        assert sent == []


def letter(inputs):
    record = inputs["contact"]
    if "Kaya" in str(record):
        raise RuntimeError("no JSON in the answer")
    name = record["name"]
    return {"recipient": name, "salutation": f"Dear {name},", "body": f"thank you for *{record['last_order']}*."}


def test_serial_letters_write_check_render_send(project, mail):
    from pathlib import Path

    import pymupdf

    assert no_python(project, "serial_letters")
    flow = load(project, "serial_letters")
    executor, agent = FlowExecutorService(), Answers(personal_letter=letter)
    executor.register_custom_handler(StepType.AGENT, agent)
    from visual_agent_forge.backend.services.flows.flow_files import take_files

    # The example list is a work file in the workbench (examples/contacts.csv),
    # copied into the run as the start does for a file input
    inputs = take_files(project, flow.inputs, start_inputs(flow, {}), "letters")
    assert inputs["contacts"] == "contacts.csv"
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="letters", inputs=inputs)
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.AWAITING_INPUT, run.error
    # One row per call, never the list
    assert len(agent.calls) == 4 and all(isinstance(c[1]["contact"], dict) for c in agent.calls)
    assert agent.calls[0][1]["contact"]["company"] == "Schulz Gardening"
    assert run.steps["review"].request["message"] == "4 letters written. Create them?"

    answer_review(executor, run, flow, project, "review", {"decision": "send", "skip": ["4"]})
    folder = Path(project.workbench_dir) / "letters"
    pdfs = sorted(p.name for p in folder.rglob("*.pdf"))
    assert pdfs == ["letter-1.pdf", "letter-2.pdf"]  # Kaya (3) failed, Nowak (4) left out
    text = pymupdf.open(next(folder.rglob("letter-1.pdf")))[0].get_text()
    assert "Schulz Gardening" in text and "22301 Hamburg" in text and "irrigation system" in text
    # Mail only where the list has an address (Weber has none); the PDF found as attachment
    assert [(m[1], m[4]) for m in mail if m[0] == "send"] == [(["petra.schulz@example.com"], ["letter-1.pdf"])]


@pytest.mark.parametrize("confidence, chosen", [(0.92, None), (0.41, "support")])
def test_triage_message_routes_when_sure_and_asks_when_not(project, monkeypatch, confidence, chosen):
    """A decision step (stand-in for System One) and a condition on its
    confidence: sure → routed at once; unsure → the person chooses, with
    the model's guess pre-selected."""
    import ollama

    from visual_agent_forge.backend.services.flows.step_handlers import decision_handler

    def systemone(model, state, questions, keep_alive=None):
        assert state.startswith("Hello, I was charged twice") and set(questions) == {"team", "urgent", "mood"}
        return ollama.SystemOneResponse(model=model, answers={
            "team": {"type": "choice", "choice": "billing", "confidence": confidence,
                     "probabilities": {"billing": 0.9, "support": 0.05, "sales": 0.03, "other": 0.02}},
            "urgent": {"type": "noul", "noul": 0.88 if confidence > 0.5 else 0.59},
            "mood": {"type": "score", "score": 0.8, "legend": {}, "probabilities": {}, "confidence": 0.6},
        }, usage={"input_tokens": 90, "output_tokens": 0})

    monkeypatch.setattr(decision_handler.ollama, "systemone", systemone)
    flow = load(project, "triage_message")
    executor = FlowExecutorService()
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s",
                       inputs={"message": flow.inputs[0].default, "threshold": 0.75})
    asyncio.run(executor.execute(run, flow, project))
    if chosen is None:
        assert run.status is FlowRunStatus.COMPLETED, run.error
        assert run.output == "To billing (urgent, the customer seems annoyed); decided by the model (92% sure)."
        return

    assert run.status is FlowRunStatus.AWAITING_INPUT, run.error
    review = next(s for path, s in run.steps.items() if path.endswith("review"))
    assert review.request["form"][0]["default"] == "billing" and "0.41" in review.request["message"]
    review.result, review.status = {"team": chosen}, StepRunStatus.COMPLETED
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error
    assert run.output == "To support (urgency unclear, the customer seems annoyed); decided by you."


def test_compare_decision_and_agent_puts_both_answers_side_by_side(project, monkeypatch):
    import ollama

    from visual_agent_forge.backend.services.flows.step_handlers import decision_handler

    def systemone(model, state, questions, keep_alive=None):
        return ollama.SystemOneResponse(model=model, answers={
            "team": {"type": "choice", "choice": "support", "confidence": 0.3852,
                     "probabilities": {"billing": 0.1831, "support": 0.7132, "sales": 0.07, "other": 0.0337}},
            "urgent": {"type": "noul", "noul": 0.7045},
            "mood": {"type": "score", "score": 0.949, "legend": {}, "confidence": 0.8439,
                     "probabilities": {"0": 0.0528, "1": 0.9461, "2": 0.0008, "3": 0.0004}},
        }, usage={"input_tokens": 60, "output_tokens": 1})

    monkeypatch.setattr(decision_handler.ollama, "systemone", systemone)
    flow = load(project, "compare_decision_agent")
    executor = FlowExecutorService()
    agent = Answers(classify_message={"team": "billing", "urgent": True, "mood": "annoyed",
                                      "reason": "A booking problem is usually about a charge."})
    executor.register_custom_handler(StepType.AGENT, agent)
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s", inputs={"message": flow.inputs[0].default})
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error
    assert agent.calls == [("classify_message", {"message": "Something is wrong with my booking! Really annoying!"})]
    assert run.output.splitlines()[:5] == [
        "| | Decision step | Agent step | Same |",
        "|---|---|---|---|",
        "| Team | support (71%, confidence 0.39) | billing | ✗ |",
        "| Urgent | yes (70%, confidence 0.12) | yes | ✓ |",
        "| Mood | annoyed (confidence 0.84) | annoyed | ✓ |",
    ]
    assert "The agent's reason: A booking problem" in run.output


def test_flow_authoring_example_passes_the_check(project):
    """The example the builder copies from is a flow the check accepts in a
    new project (its agent, task, tool and template references exist)."""
    from visual_agent_forge.backend.core.skill_loader import BUILTIN_SKILLS_DIR

    skill = (BUILTIN_SKILLS_DIR / "flow_authoring" / "SKILL.md").read_text(encoding="utf-8")
    example = skill.split("## Frontmatter", 1)[1].split("```yaml\n", 1)[1].split("```", 1)[0]
    flow = FlowLoaderService().load_flow_from_text(example + "\nThe flow.\n", "answer_by_example")
    assert [s.id for s in flow.steps] == ["draft", "review", "route"]
    problems = [p.message for p in check_flow(flow, project)]
    assert not problems, problems


# A line break inside a sentence, as text read from a PDF has them
ZEUGNIS = ("Frau Anna Beispiel war vom 1. April 2019 bis 30. September 2026 bei uns tätig. "
           "Sie hat die ihr übertragenen Aufgaben stets zu unserer\nvollen Zufriedenheit erledigt. "
           "Ihr Verhalten gegenüber Kollegen und Vorgesetzten war einwandfrei.")
# What a model answers to the redaction: a lead-in line, past tense, one
# protected wording changed ("einwandfrei" -> "tadellos")
REDIGIERT_ANTWORT = (
    "Hier ist das überarbeitete Zeugnis:\n\n"
    "Frau Anna Beispiel war vom 1. April 2019 bis 30. September 2026 bei uns tätig. "
    "Sie hat die ihr übertragenen Aufgaben zu unserer vollen Zufriedenheit erledigt. "
    "Ihr Verhalten gegenüber Kollegen und Vorgesetzten war tadellos. "
    "Wir danken ihr für die Zusammenarbeit und wünschen ihr alles Gute.")
ZEUGNIS_ANSWERS = {
    "zeugnis_warnsignale_pruefen": {
        "befunde": [{"technik": "Auslassung", "zitat": "keine Schlussformel", "deutung": "kühl",
                     "sicherheit": "mittel"}]},
    "zeugnis_form_pruefen": {
        "zeugnisart": "qualifiziertes Zeugnis", "maengel": [{"punkt": "Datum", "befund": "fehlt"}],
        "unzulaessig": [], "am_original_pruefen": ["Unterschrift"]},
}
# The area a model gives a sentence, by a word in it
ZEUGNIS_BEREICHE = {"Zufriedenheit": "Gesamtformel", "Verhalten": "Verhalten", "Fachkenntnisse": "Fachwissen"}


def answered(flow, values):
    """The review's answer as the run view sends it: unset fields empty,
    defaults applied (the draft is on by default)."""
    form = next(step for step in flow.steps if step.id == "durchsicht").form
    return validate_form_values(form, values, use_defaults=True)


class ZeugnisAgent(BaseStepHandler):
    """What zeugnis_pruefer would answer per check, without a model."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    async def execute(self, step, step_index, context, resolved_inputs):
        self.calls.append((step.task_id, resolved_inputs))
        if step.task_id == "zeugnis_satz_anpassen":
            # One sentence at a time: the closing written, a sentence lowered
            if resolved_inputs["aufgabe"] == "ergänzen":
                return {"neu": "Wir danken ihr für die Zusammenarbeit und wünschen ihr alles Gute.", "grund": "fehlt"}
            if resolved_inputs["aufgabe"] == "anheben" and "einwandfrei" in resolved_inputs["satz"]:
                return {"neu": "", "grund": "keine Tatsachen für eine bessere Note"}  # no answer
            return {"neu": " ".join(resolved_inputs["satz"].replace("stets ", "").split()), "grund": "ohne stets"}
        if step.task_id == "zeugnis_gliedern":
            # A one-line draft: one part, the performance
            return {"abschnitte": [{"nr": t["nr"], "abschnitt": "Leistung"} for t in resolved_inputs["teile"]]}
        if step.task_id == "zeugnis_abschnitt":
            return REDIGIERT_ANTWORT
        if step.task_id == "proofread_text":
            return resolved_inputs["text"].replace("Vorgesetzen", "Vorgesetzten")
        if step.task_id == "zeugnis_saetze_zuordnen":
            return {"saetze": [{"nr": t["nr"], "bereich": next(
                (b for word, b in ZEUGNIS_BEREICHE.items() if word in t["text"]), "ohne Bewertung")}
                for t in resolved_inputs["teile"]]}
        if step.task_id == "zeugnis_satz_bewerten":
            return {"note": 3, "grund": "ohne stets"}
        return ZEUGNIS_ANSWERS[step.task_id]


@pytest.mark.parametrize("decision", ["Fertig", "Zeugnis anpassen"])
def test_arbeitszeugnis_pruefen_grades_sentence_by_sentence(project, decision):
    flow = load(project, "arbeitszeugnis_pruefen")
    executor, agent = FlowExecutorService(), ZeugnisAgent()
    executor.register_custom_handler(StepType.AGENT, agent)
    # As the run manager starts it: optional inputs left empty are None
    inputs = validate_form_values(flow.inputs, {"zeugnis": ZEUGNIS}, use_defaults=True)
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s", inputs=inputs)

    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.AWAITING_INPUT, run.error
    # No PDF given: the pasted text is checked, as sentences ('1. April' is no end)
    assert run.results["text"] == ZEUGNIS
    assert [task for task, _ in agent.calls] == [
        "zeugnis_saetze_zuordnen", "zeugnis_satz_bewerten", "zeugnis_warnsignale_pruefen", "zeugnis_form_pruefen"]
    assert [t["nr"] for t in agent.calls[0][1]["teile"]] == [1, 2, 3]
    # One sentence per call; the overall formula is graded by code, not asked
    assert agent.calls[1][1] == {"satz": "Ihr Verhalten gegenüber Kollegen und Vorgesetzten war einwandfrei.",
                                 "bereich": "Verhalten"}
    assert agent.calls[2][1] == {"zeugnis": ZEUGNIS}
    result = run.results["bewertung"]
    # Code computes: overall formula and behaviour count twice, (2*2 + 3*2) / 4
    assert result["gesamtnote"] == 2.5 and result["spanne"] == "2 bis 3" and result["noten_von"] == "Regel 1, Agent 1"
    assert result["saetze"] == [
        {"bereich": "Gesamtformel", "zitat": "Sie hat die ihr übertragenen Aufgaben stets zu unserer\nvollen Zufriedenheit erledigt.",
         "note": 2, "grund": "Formel 'volle'", "von": "Regel"},
        {"bereich": "Verhalten", "zitat": "Ihr Verhalten gegenüber Kollegen und Vorgesetzten war einwandfrei.",
         "note": 3, "grund": "ohne stets", "von": "Agent"}]
    # What is missing, found by code: areas, the customers, the closing
    assert result["hinweise"] == [
        "Kein Satz zu: Engagement, Fachwissen, Arbeitsweise, Arbeitserfolg, Schlussformel",
        "Verhalten ohne: Kunden (Kunden nur, wenn die Stelle Kundenkontakt hat)"]
    # The graded sentences, one line each, protected in a later redaction
    assert result["zitate"][0] == "Sie hat die ihr übertragenen Aufgaben stets zu unserer vollen Zufriedenheit erledigt."
    assert result["warnsignale"] == ZEUGNIS_ANSWERS["zeugnis_warnsignale_pruefen"]["befunde"]
    assert result["form"] == ZEUGNIS_ANSWERS["zeugnis_form_pruefen"]
    # The review shows the data as it is and names the grade
    from visual_agent_forge.frontend.components.flow_ui.readable import readable
    shown = readable(result)
    assert "**Gesamtnote:** 2.5" in shown and "| Auslassung | keine Schlussformel | kühl | mittel |" in shown

    review = run.steps["durchsicht"]
    # Target grade 3: the overall formula (2) is lowered, behaviour (3) stays,
    # the missing closing gets a sentence; with a free-text note
    review.result = answered(flow, {"weiter": decision, "zielnote": "3", "hinweise": "Schluss ohne Bedauern"})
    review.status = StepRunStatus.COMPLETED
    asyncio.run(executor.execute(run, flow, project))
    if decision == "Zeugnis anpassen":
        # Code built the draft; it waits for the person to edit and take it
        assert run.status is FlowRunStatus.AWAITING_INPUT, run.error
        draft = run.steps["umformulieren.then.angepasst"].result
        assert draft["applied"] == 2 and draft["not_found"] == [] and draft["offen"] == []
        assert ("Sie hat die ihr übertragenen Aufgaben zu unserer vollen Zufriedenheit erledigt. "
                "Ihr Verhalten gegenüber Kollegen und Vorgesetzten war einwandfrei.") in draft["text"]
        assert draft["text"].endswith("\n\nWir danken ihr für die Zusammenarbeit und wünschen ihr alles Gute.")
        assert draft["text"].startswith("Frau Anna Beispiel war vom 1. April 2019")  # the rest unchanged
        assert [e["new"] for e in draft["edits"]] == [
            "Sie hat die ihr übertragenen Aufgaben zu unserer vollen Zufriedenheit erledigt."]
        final = run.steps["umformulieren.then.endfassung"]
        assert "2 Satz/Sätze auf Note 3 gebracht." in final.request["message"]
        final.result, final.status = {"zeugnis": draft["text"] + " (bearbeitet)"}, StepRunStatus.COMPLETED
        asyncio.run(executor.execute(run, flow, project))
        assert run.status is FlowRunStatus.COMPLETED, run.error
        assert run.output == {"zeugnis": draft["text"] + " (bearbeitet)"}
        # One call per sentence off the target: the formula (2 → 3) and the
        # missing closing; behaviour (3) stays. The note also started the redaction
        assert [task for task, _ in agent.calls[4:]] == [
            "zeugnis_satz_anpassen", "zeugnis_satz_anpassen", "zeugnis_gliedern", "zeugnis_abschnitt"]
        _, lower = agent.calls[4]
        assert lower == {"satz": "Sie hat die ihr übertragenen Aufgaben stets zu unserer\nvollen Zufriedenheit erledigt.",
                         "bereich": "Gesamtformel", "note": 2, "zielnote": "3", "aufgabe": "absenken",
                         "hinweise": "Schluss ohne Bedauern"}
        assert agent.calls[5][1]["aufgabe"] == "ergänzen"
        # The task's prompt: this sentence, its grade and the direction
        from visual_agent_forge.backend.core import task_loader
        from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import render_task_prompt
        task = task_loader.load_from_file(task_loader.task_file(project.tasks_dir, "zeugnis_satz_anpassen"))
        prompt = render_task_prompt(task, lower)
        assert "(Gesamtformel, jetzt Note 2) auf Note\n3: **absenken**" in prompt and "Codesätze" in prompt
        assert "Schluss ohne Bedauern" in prompt
        lifted = render_task_prompt(task, lower | {"zielnote": "1", "aufgabe": "anheben", "hinweise": ""})
        assert "Hinweise" not in lifted and "setze `[…]`" in lifted
    else:
        assert run.status is FlowRunStatus.COMPLETED, run.error
        assert len(agent.calls) == 4 and run.output == result


def test_arbeitszeugnis_pruefen_needs_a_text(project):
    flow = load(project, "arbeitszeugnis_pruefen")
    executor = FlowExecutorService()
    executor.register_custom_handler(StepType.AGENT, ZeugnisAgent())
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s",
                       inputs=validate_form_values(flow.inputs, {}, use_defaults=True))
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.FAILED and "Kein Zeugnis" in (run.error or "")


def test_zeugnis_skills_stay_small():
    """The checks run on local models: every zeugnis skill loads in one call
    and stays small next to the reference itself."""
    skills = settings.TEMPLATES_DIR / "skills" / "arbeitszeugnis"  # grouped in one folder
    for name in ("arbeitszeugnis", "zeugnis_leistung", "zeugnis_verhalten", "zeugnis_warnsignale",
                 "zeugnis_form", "zeugnis_schreiben", "zeugnis_redaktion"):
        text = (skills / name / "SKILL.md").read_text(encoding="utf-8")
        assert len(text) < 7000, f"{name}: {len(text)} characters"


class ZeugnisDecision(BaseStepHandler):
    """What nimble would answer per sentence: behaviour as grade 5 but
    unsure (0.77), knowledge as grade 3 and sure (0.95)."""

    def __init__(self) -> None:
        self.states: list[str] = []

    async def execute(self, step, step_index, context, resolved_inputs):
        state = context.scope_inputs["satz"]["satz"]  # what "{{ satz.satz }}" gives
        self.states.append(state)
        if "Verhalten" in state:
            return {"note": {"score": 1.0, "level": "Note 5", "confidence": 0.77}}
        return {"note": {"score": 3.0, "level": "Note 3", "confidence": 0.95}}


def test_arbeitszeugnis_decision_sorts_first_and_the_agent_grades_the_unsure(project):
    flow = load(project, "arbeitszeugnis_pruefen")
    executor, decision, agent = FlowExecutorService(), ZeugnisDecision(), ZeugnisAgent()
    executor.register_custom_handler(StepType.AGENT, agent)
    executor.register_custom_handler(StepType.DECISION, decision)
    text = ZEUGNIS + " Sie verfügte über solide Fachkenntnisse."
    inputs = validate_form_values(flow.inputs, {"zeugnis": text, "methode": "Decision vorsortieren"},
                                  use_defaults=True)
    assert inputs["schwelle"] == 0.8
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s", inputs=inputs)

    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.AWAITING_INPUT, run.error
    # Behaviour and knowledge go to the decision, not the overall formula (code knows it better)
    assert decision.states == ["Ihr Verhalten gegenüber Kollegen und Vorgesetzten war einwandfrei.",
                               "Sie verfügte über solide Fachkenntnisse."]
    # Behaviour below the threshold: the agent grades it and its grade counts;
    # knowledge above it: the decision's grade stands, no agent call
    asked = [inputs["satz"] for task, inputs in agent.calls if task == "zeugnis_satz_bewerten"]
    assert asked == ["Ihr Verhalten gegenüber Kollegen und Vorgesetzten war einwandfrei."]
    result = run.results["bewertung"]
    graded = {row["bereich"]: (row["note"], row["von"]) for row in result["saetze"]}
    assert graded == {"Gesamtformel": (2, "Regel"), "Verhalten": (3, "Agent"), "Fachwissen": (3, "Decision")}
    assert result["saetze"][2]["grund"] == "Konfidenz 0.95"
    assert result["noten_von"] == "Regel 1, Agent 1, Decision 1"


def test_arbeitszeugnis_threshold_is_an_input(project):
    """A lower threshold leaves the behaviour sentence to the decision."""
    flow = load(project, "zeugnis_pruefen")
    executor, decision, agent = FlowExecutorService(), ZeugnisDecision(), ZeugnisAgent()
    executor.register_custom_handler(StepType.AGENT, agent)
    executor.register_custom_handler(StepType.DECISION, decision)
    inputs = validate_form_values(flow.inputs, {"zeugnis": ZEUGNIS, "methode": "Decision vorsortieren",
                                                "schwelle": "0.7"}, use_defaults=True)
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s", inputs=inputs)
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error
    assert "zeugnis_satz_bewerten" not in [task for task, _ in agent.calls]
    assert [(row["note"], row["von"]) for row in run.output["saetze"]] == [(2, "Regel"), (5, "Decision")]


def test_arbeitszeugnis_agent_per_sentence_runs_no_decision(project):
    flow = load(project, "arbeitszeugnis_pruefen")
    executor, decision = FlowExecutorService(), ZeugnisDecision()
    executor.register_custom_handler(StepType.AGENT, ZeugnisAgent())
    executor.register_custom_handler(StepType.DECISION, decision)
    inputs = validate_form_values(flow.inputs, {"zeugnis": ZEUGNIS}, use_defaults=True)
    assert inputs["methode"] == "Agent je Satz"
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s", inputs=inputs)
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.AWAITING_INPUT, run.error
    assert decision.states == [] and run.results["bewertung"]["noten_von"] == "Regel 1, Agent 1"


class BrokenDecision(BaseStepHandler):
    async def execute(self, step, step_index, context, resolved_inputs):
        raise RuntimeError("model 'nimble' not found")


def test_a_sentence_that_could_not_be_graded_is_named(project):
    """Without nimble the decision fails per sentence: the report says so
    instead of computing a grade from what is left without a word."""
    flow = load(project, "zeugnis_pruefen")
    executor = FlowExecutorService()
    executor.register_custom_handler(StepType.AGENT, ZeugnisAgent())
    executor.register_custom_handler(StepType.DECISION, BrokenDecision())
    inputs = validate_form_values(flow.inputs, {"zeugnis": ZEUGNIS, "methode": "Decision vorsortieren"},
                                  use_defaults=True)
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s", inputs=inputs)
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error
    hint = run.output["hinweise"][0]
    assert hint.startswith("Nicht bewertet: 1 Satz/Sätze (") and "nimble" in hint
    assert hint.endswith("„Ihr Verhalten gegenüber Kollegen und Vorgesetzten war einwandfrei.“")
    assert [row["bereich"] for row in run.output["saetze"]] == ["Gesamtformel"]


def test_zeugnis_pruefen_finds_what_does_not_fit(project):
    """A sub-grade two grades off the overall formula, a closing without
    regret: code names both; the reason for leaving counts toward nothing."""
    flow = load(project, "zeugnis_pruefen")
    executor, agent = FlowExecutorService(), ZeugnisAgent()
    executor.register_custom_handler(StepType.AGENT, agent)
    text = ("Sie erledigte ihre Aufgaben stets zu unserer vollsten Zufriedenheit. Sie besaß Fachkenntnisse. "
            "Sie verlässt uns auf eigenen Wunsch. Wir danken ihr und wünschen ihr alles Gute.")
    bereiche = {"Zufriedenheit": "Gesamtformel", "Fachkenntnisse": "Fachwissen", "Wunsch": "Ausscheiden",
                "danken": "Schlussformel"}
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s",
                       inputs=validate_form_values(flow.inputs, {"zeugnis": text}, use_defaults=True))
    import unittest.mock
    with unittest.mock.patch.dict(ZEUGNIS_BEREICHE, bereiche, clear=True):
        asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error
    result = run.output
    # Formula 1 (by rule), knowledge 3: (1*2 + 3) / 3; leaving and closing do not count
    assert result["gesamtnote"] == 1.7 and result["spanne"] == "1 bis 3"
    assert "Fachwissen (Note 3) passt nicht zur Gesamtformel (Note 1)" in result["hinweise"]
    assert "Schlussformel ohne: Bedauern" in result["hinweise"]
    asked = [inputs["bereich"] for task, inputs in agent.calls if task == "zeugnis_satz_bewerten"]
    assert asked == ["Fachwissen", "Ausscheiden", "Schlussformel"]


def test_every_zeugnis_task_names_exactly_one_skill():
    """Each step of the flow loads one small skill: a task that sends the
    model to several skills fills a local model's context (seen with the
    rewrite step loading four)."""
    import re

    import jinja2

    skills = {"arbeitszeugnis", "zeugnis_leistung", "zeugnis_verhalten", "zeugnis_warnsignale",
              "zeugnis_form", "zeugnis_schreiben", "zeugnis_redaktion"}
    tasks = sorted((settings.TEMPLATES_DIR / "tasks" / "arbeitszeugnis").glob("*.md"))
    assert len(tasks) == 7
    for path in tasks:
        template = jinja2.Environment(undefined=jinja2.ChainableUndefined).from_string(path.read_text(encoding="utf-8").split("---", 2)[2])
        # A task may pick its skill by an input: each choice names one
        for bereich in ("Fachwissen", "Verhalten"):
            body = template.render(bereich=bereich, zielnote="2", zeugnis="Text", text="Text", teile=[], geschuetzt=[])
            named = {name for name in re.findall(r"`(\w+)`", body) if name in skills}
            # One skill, or none where the task has all it needs
            assert len(named) <= 1, f"{path.name} names {sorted(named)}"


def test_arbeitszeugnis_redaction_is_checked_by_code(project):
    """Ticked options send the draft to the redaction flow, section by
    section; code then shows what changed, counts words and warns when a
    grading wording is gone."""
    flow = load(project, "arbeitszeugnis_pruefen")
    executor, agent = FlowExecutorService(), ZeugnisAgent()
    executor.register_custom_handler(StepType.AGENT, agent)
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s",
                       inputs=validate_form_values(flow.inputs, {"zeugnis": ZEUGNIS}, use_defaults=True))
    asyncio.run(executor.execute(run, flow, project))
    review = run.steps["durchsicht"]
    review.result = answered(flow, {"weiter": "Zeugnis anpassen", "zielnote": "3", "endzeugnis": True,
                                    "austritt": "zum 30. September 2026 auf eigenen Wunsch",
                                    "korrektur": True, "max_woerter": 40})
    review.status = StepRunStatus.COMPLETED
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.AWAITING_INPUT, run.error

    task, inputs = next((t, i) for t, i in agent.calls if t == "zeugnis_abschnitt")
    draft = run.steps["umformulieren.then.angepasst"].result
    # One line, one section: the whole draft in one call
    assert inputs["abschnitt"] == "Leistung"
    assert inputs["text"].split() == draft["text"].split()
    # Protected: the new wordings and the graded quotes
    assert "Sie hat die ihr übertragenen Aufgaben zu unserer vollen Zufriedenheit erledigt." in inputs["geschuetzt"]
    assert "Ihr Verhalten gegenüber Kollegen und Vorgesetzten war einwandfrei." in inputs["geschuetzt"]
    assert inputs["endzeugnis"] is True and inputs["austritt"].startswith("zum 30. September")
    assert "straffen" not in inputs  # no box: the company description goes into the free-text notes

    check = run.steps["umformulieren.then.redigieren"].result
    assert check["text"].startswith("Frau Anna Beispiel")  # the lead-in line is gone
    assert check["missing"] == ["Ihr Verhalten gegenüber Kollegen und Vorgesetzten war einwandfrei."]
    assert check["over_limit"]
    # "einwandfrei" -> "tadellos" is more than an ending: a warning
    assert [(d["passage"], d["only_endings"]) for d in check["missing_details"]] == [
        ("Ihr Verhalten gegenüber Kollegen und Vorgesetzten war einwandfrei.", False)]
    assert {"before": "Ihr Verhalten gegenüber Kollegen und Vorgesetzten war einwandfrei.",
            "after": "Ihr Verhalten gegenüber Kollegen und Vorgesetzten war tadellos."} in check["changed"]
    final = run.steps["umformulieren.then.endfassung"]

    # The task's prompt lists only the ticked jobs and the protected wordings
    from visual_agent_forge.backend.core import task_loader
    from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import render_task_prompt
    task = task_loader.load_from_file(task_loader.task_file(project.tasks_dir, "zeugnis_abschnitt"))
    prompt = render_task_prompt(task, inputs)
    assert "- Endzeugnis: Tätigkeit, Leistung und Verhalten in die Vergangenheit" in prompt and "Schreibe den Schluss neu" not in prompt
    # Spelling is not one of its jobs: a step of its own comes after it
    assert "Rechtschreibung" not in prompt and "korrektur" not in inputs
    task_ids = [t for t, _ in agent.calls]
    assert task_ids[-1] == "proofread_text" and task_ids.index("zeugnis_abschnitt") < task_ids.index("proofread_text")
    assert agent.calls[-1][1]["text"].startswith("Frau Anna Beispiel")  # the revised text, without the lead-in
    assert "straffen" not in prompt.split("<abschnitt>")[0].lower()
    assert "- „Ihr Verhalten gegenüber Kollegen und Vorgesetzten war einwandfrei.“" in prompt
    # A graded quote replaced before the redaction is not listed as protected
    assert "- „stets zu unserer vollen Zufriedenheit“" not in prompt

    final.result, final.status = {"zeugnis": check["text"]}, StepRunStatus.COMPLETED
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED and run.output == {"zeugnis": check["text"]}


def test_arbeitszeugnis_free_notes_alone_start_the_redaction(project):
    """No box ticked, only a note ('Unternehmensdarstellung straffen'): the
    whole draft is revised with that note."""
    flow = load(project, "arbeitszeugnis_pruefen")
    executor, agent = FlowExecutorService(), ZeugnisAgent()
    executor.register_custom_handler(StepType.AGENT, agent)
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s",
                       inputs=validate_form_values(flow.inputs, {"zeugnis": ZEUGNIS}, use_defaults=True))
    asyncio.run(executor.execute(run, flow, project))
    review = run.steps["durchsicht"]
    review.result = answered(flow, {"weiter": "Zeugnis anpassen", "zielnote": "2",
                                    "hinweise": "Unternehmensdarstellung auf zwei Sätze straffen"})
    review.status = StepRunStatus.COMPLETED
    asyncio.run(executor.execute(run, flow, project))
    task, inputs = agent.calls[-1]
    assert task == "zeugnis_abschnitt" and inputs["hinweise"] == "Unternehmensdarstellung auf zwei Sätze straffen"
    assert not inputs["endzeugnis"] and "proofread_text" not in [t for t, _ in agent.calls]
    # Behaviour (grade 3) got no new sentence: the last review names it, the
    # overall formula (already grade 2) is not touched
    message = run.steps["umformulieren.then.endfassung"].request["message"]
    assert ("**Ohne Vorschlag, bitte von Hand anpassen:** „Ihr Verhalten gegenüber Kollegen und Vorgesetzten "
            "war einwandfrei.“.") in message
    assert [t for t, _ in agent.calls[4:6]] == ["zeugnis_satz_anpassen", "zeugnis_satz_anpassen"]  # behaviour, closing


class SatzDecision(BaseStepHandler):
    """A stand-in for nimble that grades every sentence 2 (score 4 of 0-5)."""

    def __init__(self) -> None:
        self.states: list[str] = []

    async def execute(self, step, step_index, context, resolved_inputs):
        self.states.append(step.state)
        return {"note": {"score": 4.2, "level": "Note 2", "confidence": 0.7}}


class SatzAgent(BaseStepHandler):
    """A stand-in for the agent: grade 1 for 'sehr' or 'vollsten', else 3."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def execute(self, step, step_index, context, resolved_inputs):
        self.calls.append(resolved_inputs)
        satz = resolved_inputs["satz"]
        return {"note": 1 if "sehr" in satz or "vollsten" in satz else 3, "grund": "Signalwörter"}


@pytest.mark.parametrize("with_agent", [False, True])
def test_zeugnis_testsatz_counts_hits_per_method(project, with_agent):
    """The sample list (16 sentences with known grades) through both methods:
    code counts hits, near misses and the sentences that differ."""
    flow = load(project, "zeugnis_testsatz")
    executor, decision, agent = FlowExecutorService(), SatzDecision(), SatzAgent()
    executor.register_custom_handler(StepType.DECISION, decision)
    executor.register_custom_handler(StepType.AGENT, agent)
    inputs = validate_form_values(flow.inputs, {"agent": with_agent}, use_defaults=True)
    inputs = take_files(project, flow.inputs, inputs, "s")  # the example list from the workbench
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s", inputs=inputs)
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error

    assert len(decision.states) == 16
    result = run.output
    methods = {m["methode"]: m for m in result["methoden"]}
    # Every sentence graded 2: the four grade-2 sentences are hits
    assert methods["decision"] == {"methode": "decision", "saetze": 16, "treffer": "25%",
                                   "hoechstens_eine_daneben": "75%", "zu_gut": 8, "zu_streng": 4}
    # The overall formula also by rule: the five formula sentences, all hits
    assert methods["code"] == {"methode": "code", "saetze": 5, "treffer": "100%",
                               "hoechstens_eine_daneben": "100%", "zu_gut": 0, "zu_streng": 0}
    assert ("agent" in methods) is with_agent and len(agent.calls) == (16 if with_agent else 0)
    if with_agent:
        assert agent.calls[0] == {"satz": "Sie erledigte die ihr übertragenen Aufgaben stets zu unserer vollsten "
                                          "Zufriedenheit.", "bereich": "Gesamtformel"}
    rows = {r["bereich"]: r for r in result["je_bereich"]}
    assert rows["Gesamtformel"]["saetze"] == 5 and rows["Gesamtformel"]["decision"] == 1
    # Every decision at confidence 0.7: one band; the agent's hits beside it
    assert [(b["konfidenz"], b["saetze"]) for b in result["je_konfidenz"]] == [("0.7–0.9", 11)]
    assert ("agent" in result["je_konfidenz"][0]) and (result["je_konfidenz"][0]["agent"] != "–") is with_agent
    if with_agent:
        # Below 0.7 all stay with the decision, from 0.8 all go to the agent
        thresholds = {t["schwelle"]: t for t in result["schwellen"]}
        assert thresholds["0.7"]["an_agent"] == "0%" and thresholds["0.8"]["an_agent"] == "100%"
        assert thresholds["0.8"]["treffer"] == thresholds["nur Agent"]["treffer"]
        assert thresholds["nur Decision"]["treffer"] == thresholds["0.5"]["treffer"]
    else:
        assert "schwellen" not in result
    assert result["abweichungen"][0]["soll"] == 1 and result["abweichungen"][0]["decision"] == 2


def test_zeugnis_testsatz_takes_only_the_chosen_areas(project):
    flow = load(project, "zeugnis_testsatz")
    executor, decision = FlowExecutorService(), SatzDecision()
    executor.register_custom_handler(StepType.DECISION, decision)
    inputs = validate_form_values(flow.inputs, {"bereiche": "Verhalten"}, use_defaults=True)
    inputs = take_files(project, flow.inputs, inputs, "s")
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s", inputs=inputs)
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error
    assert len(decision.states) == 4 and [r["bereich"] for r in run.output["je_bereich"]] == ["Verhalten"]
    # No formula, no agent: only the decision column
    assert [m["methode"] for m in run.output["methoden"]] == ["decision"]
    assert set(run.output["je_bereich"][0]) == {"bereich", "saetze", "decision"}


@pytest.mark.parametrize("satz, note", [
    ("Sie erledigte die ihr übertragenen Aufgaben stets zu unserer vollsten Zufriedenheit.", 1),
    ("Seine Leistungen fanden stets unsere vollste Zufriedenheit.", 1),
    ("Er erledigte die Aufgaben zu unserer vollsten Zufriedenheit.", 2),
    ("Sie bewältigte ihren Aufgabenbereich stets zu unserer vollen Zufriedenheit.", 2),
    ("Er erledigte die ihm übertragenen Aufgaben zu unserer vollen Zufriedenheit.", 3),
    ("Sie erledigte die Aufgaben stets zu unserer Zufriedenheit.", 3),
    ("Ihre Leistungen fanden unsere Zufriedenheit.", 4),
    ("Er erledigte die Aufgaben meist zu unserer Zufriedenheit.", 5),
    ("Seinen Aufgabenbereich bewältigte er ordnungsgemäß.", 5),
    ("Sie hat sich bemüht, die Aufgaben zu unserer Zufriedenheit zu erledigen.", 6),
])
def test_overall_formula_by_rule(satz, note):
    import importlib.util

    path = settings.TEMPLATES_DIR / "scripts" / "zeugnis_gesamtformel.py"
    spec = importlib.util.spec_from_file_location("zeugnis_gesamtformel", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.zeugnis_gesamtformel(satz)["note"] == note
    # No formula in the sentence: no grade, the model's stays
    assert module.zeugnis_gesamtformel("Er setzte Mitarbeiter ordnungsgemäß ein.") is None


def test_arbeitszeugnis_overall_formula_without_a_formula_goes_to_the_agent(project):
    """A sentence the model calls the overall formula but that has none the
    rule knows: the agent grades it instead."""
    flow = load(project, "zeugnis_pruefen")
    executor, agent = FlowExecutorService(), ZeugnisAgent()
    executor.register_custom_handler(StepType.AGENT, agent)
    text = "Ihre Arbeit fand unsere Anerkennung. Sie arbeitete stets zu unserer vollen Zufriedenheit."
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s",
                       inputs=validate_form_values(flow.inputs, {"zeugnis": text}, use_defaults=True))
    import unittest.mock
    with unittest.mock.patch.dict(ZEUGNIS_BEREICHE, {"Anerkennung": "Gesamtformel", "Zufriedenheit": "Gesamtformel"},
                                  clear=True):
        asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error
    asked = [inputs["satz"] for task, inputs in agent.calls if task == "zeugnis_satz_bewerten"]
    assert asked == ["Ihre Arbeit fand unsere Anerkennung."]
    grades = {x["zitat"]: (x["note"], x["grund"]) for x in run.output["saetze"]}
    assert grades == {"Ihre Arbeit fand unsere Anerkennung.": (3, "ohne stets"),
                      "Sie arbeitete stets zu unserer vollen Zufriedenheit.": (2, "Formel 'volle'")}

ZEUGNIS_ABSAETZE = (
    "Zwischenzeugnis\n\n"
    "Frau Anna Beispiel ist seit dem 1. April 2019 bei uns als Referentin tätig.\n\n"
    "Die Beispiel GmbH ist ein Hersteller von Messgeräten mit 400 Mitarbeitenden, gegründet 1950, "
    "mit Standorten in Hamburg, Bremen, Kiel und Lübeck sowie Vertrieb in ganz Europa und Asien.\n\n"
    "Sie erledigt die ihr übertragenen Aufgaben stets zu unserer vollen Zufriedenheit.\n\n"
    "Hamburg, 30. September 2026")


class AbschnittAgent(BaseStepHandler):
    """Labels parts by a word they contain; revises a section by marking it."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    async def execute(self, step, step_index, context, resolved_inputs):
        self.calls.append((step.task_id, resolved_inputs))
        if step.task_id == "zeugnis_gliedern":
            names = {"Zwischenzeugnis": "Überschrift", "tätig": "Einleitung", "GmbH": "Unternehmen",
                     "Zufriedenheit": "Leistung", "Hamburg,": "Ort und Datum"}
            return {"abschnitte": [{"nr": t["nr"], "abschnitt": next(v for k, v in names.items() if k in t["text"])}
                                   for t in resolved_inputs["teile"]]}
        return "Hier ist der Abschnitt:\n" + resolved_inputs["text"].replace("Messgeräten", "Messgeräten.")[:60]


def test_zeugnis_redigieren_goes_section_by_section(project):
    """A word limit: only the company description is shortened (one call
    with a target), the other sections stay as they were, without a call."""
    flow = load(project, "zeugnis_redigieren")
    executor, agent = FlowExecutorService(), AbschnittAgent()
    executor.register_custom_handler(StepType.AGENT, agent)
    inputs = validate_form_values(flow.inputs, {"zeugnis": ZEUGNIS_ABSAETZE, "max_woerter": 45}, use_defaults=True)
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s", inputs=inputs)
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error

    assert [task for task, _ in agent.calls] == ["zeugnis_gliedern", "zeugnis_abschnitt"]
    task, call = agent.calls[1]
    # 13 words too many; the company description has 28 and keeps at least 20
    assert call["abschnitt"] == "Unternehmen" and call["ziel_woerter"] == 20
    check = run.output
    paragraphs = check["text"].split("\n\n")
    assert len(paragraphs) == 5 and paragraphs[0] == "Zwischenzeugnis"  # lead-in gone, others original
    assert paragraphs[2].startswith("Die Beispiel GmbH") and paragraphs[3] == ZEUGNIS_ABSAETZE.split("\n\n")[3]
    assert check["words_before"] == 58 and check["words_after"] < 58


def test_zeugnis_redigieren_endzeugnis_writes_the_closing_in_the_target_grade(project):
    from visual_agent_forge.backend.core import task_loader
    from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import render_task_prompt

    task = task_loader.load_from_file(task_loader.task_file(project.tasks_dir, "zeugnis_abschnitt"))
    prompt = render_task_prompt(task, {
        "abschnitt": "Schluss", "text": "Wir danken ihr für die bisherige Arbeit.", "endzeugnis": True,
        "zielnote": "2", "austritt": "zum 30. September 2026 auf eigenen Wunsch", "korrektur": False,
        "ziel_woerter": "", "hinweise": "", "geschuetzt": ["stets zu unserer vollen Zufriedenheit"]})
    assert "Schreibe den Schluss neu, in Note 2" in prompt and "danken für die gute Zusammenarbeit" in prompt
    assert "Austritt: zum 30. September 2026 auf eigenen Wunsch" in prompt
    # Only the protected wordings of this section are listed
    assert "vollen Zufriedenheit" not in prompt and "Rechtschreibung" not in prompt



def test_zeugnis_redigieren_endzeugnis_keeps_the_present_tense_where_it_belongs(project):
    """The company still exists and a trait still holds: the company
    description is not sent for the tense alone, and every section is told
    to keep personality traits in the present tense."""
    from visual_agent_forge.backend.core import task_loader
    from visual_agent_forge.backend.forge.ollama_agent.job_execution_factory import render_task_prompt

    flow = load(project, "zeugnis_redigieren")
    executor, agent = FlowExecutorService(), AbschnittAgent()
    executor.register_custom_handler(StepType.AGENT, agent)
    inputs = validate_form_values(flow.inputs, {"zeugnis": ZEUGNIS_ABSAETZE, "endzeugnis": True}, use_defaults=True)
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s", inputs=inputs)
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error
    sent = [call["abschnitt"] for task, call in agent.calls if task == "zeugnis_abschnitt"]
    assert sent == ["Überschrift", "Einleitung", "Leistung"]

    task = task_loader.load_from_file(task_loader.task_file(project.tasks_dir, "zeugnis_abschnitt"))
    base = {"text": "Sie ist eine kontaktfreudige Persönlichkeit.", "endzeugnis": True, "zielnote": "2",
            "austritt": "", "ziel_woerter": "", "hinweise": "", "geschuetzt": []}
    verhalten = render_task_prompt(task, {**base, "abschnitt": "Verhalten"})
    assert "in die Vergangenheit" in verhalten and "Im Präsens bleiben Persönlichkeitsmerkmale" in verhalten
    unternehmen = render_task_prompt(task, {**base, "abschnitt": "Unternehmen", "hinweise": "kürzer"})
    assert "bleibt im Präsens" in unternehmen and "in die Vergangenheit" not in unternehmen

class ProofreaderAgent(BaseStepHandler):
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def execute(self, step, step_index, context, resolved_inputs):
        self.calls.append({"agent": step.agent_id, **resolved_inputs})
        return "Hier der korrigierte Text:\n" + resolved_inputs["text"].replace("Rechtschreibfeler", "Rechtschreibfehler")


def test_proofread_text_goes_paragraph_by_paragraph_with_the_proofreader(project):
    """Spelling in a step of its own: one small call per paragraph with an
    agent without tools and thinking; every change is shown."""
    flow = load(project, "proofread_text")
    executor, agent = FlowExecutorService(), ProofreaderAgent()
    executor.register_custom_handler(StepType.AGENT, agent)
    text = "Erster Absatz ohne Fehler.\n\nZweiter Absatz mit einem Rechtschreibfeler.\n\nDritter Absatz."
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s",
                       inputs=validate_form_values(flow.inputs, {"text": text}, use_defaults=True))
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error
    assert [c["agent"] for c in agent.calls] == ["proofreader"] * 3
    assert run.output["text"] == text.replace("Rechtschreibfeler", "Rechtschreibfehler")
    assert run.output["changed"] == [{"before": "Zweiter Absatz mit einem Rechtschreibfeler.",
                                      "after": "Zweiter Absatz mit einem Rechtschreibfehler."}]


def test_the_proofreader_has_no_tools_and_does_not_think(project):
    from visual_agent_forge.backend.core import agent_loader

    agent = agent_loader.load_from_file(agent_loader.agent_file(project, "proofreader")[1])
    assert agent.max_tool_turns == 0 and not agent.tools and agent.options.model_dump().get("think") is False


def test_arbeitszeugnis_writing_runs_on_its_own_agent(project):
    """Checking on zeugnis_pruefer, writing on zeugnis_schreiber: so the
    writing steps can get a larger model than the checks."""
    agents = {}
    for flow_id in ("arbeitszeugnis_pruefen", "zeugnis_pruefen", "zeugnis_anpassen", "zeugnis_redigieren"):
        def walk(steps):
            for step in steps or []:
                if step.agent_id:
                    agents[step.task_id] = step.agent_id
                walk(step.steps), walk(step.then_steps), walk(step.else_steps)
        walk(load(project, flow_id).steps)
    assert agents["zeugnis_satz_anpassen"] == agents["zeugnis_abschnitt"] == "zeugnis_schreiber"
    assert {agents[t] for t in ("zeugnis_saetze_zuordnen", "zeugnis_satz_bewerten", "zeugnis_form_pruefen", "zeugnis_gliedern")} == {
        "zeugnis_pruefer"}


def test_mail_answers_name_id_and_folder():
    """A skill's answer format wins over the agent's general rule: the
    search skill itself must ask for ID and folder, or Trico gets none."""
    text = (settings.TEMPLATES_DIR / "skills" / "email_search" / "SKILL.md").read_text(encoding="utf-8")
    answer = text.split("## 3. Answer", 1)[1]
    assert "**ID and folder**" in answer and "4711 (INBOX)" in answer


def test_flow_authoring_decision_example_passes_the_check(project):
    """The decision example of the builder's skill is a flow the check
    accepts, and its references reach into one question's answer."""
    from visual_agent_forge.backend.core.skill_loader import BUILTIN_SKILLS_DIR

    skill = (BUILTIN_SKILLS_DIR / "flow_authoring" / "SKILL.md").read_text(encoding="utf-8")
    example = skill.split("## Decisions", 1)[1].split("```yaml\n", 1)[1].split("```", 1)[0]
    text = "---\nname: Triage\ninputs:\n  - name: message\n    type: text\n" + example + "---\nThe flow.\n"
    flow = FlowLoaderService().load_flow_from_text(text, "triage_by_example")
    assert [s.id for s in flow.steps] == ["triage", "route"]
    assert set(flow.steps[0].questions) == {"team", "urgent", "mood"}
    problems = [p.message for p in check_flow(flow, project)]
    assert not problems, problems


# Answers of a builder that gets a tool name wrong first and a quoted
# description only on the second try (as gemma4 did in a real session)
BUILT_FLOW = """---
name: Split and sort
inputs:
  - name: text
    type: textarea
steps:
  - id: parts
    type: tool
    tool: {tool}
    inputs:
      text: "{{{{ inputs.text }}}}"
  - id: sort
    type: agent
    agent_id: vaf_default
    task_id: sort_part
    inputs:
      text: "{{{{ steps.parts.parts }}}}"
---
"""
BUILT_TASK = """---
name: sort_part
description: {description}
input_variables: [text]
---
Sort {{{{ text }}}}
"""


class BuilderAgent(BaseStepHandler):
    """vaf_builder without a model: each answer from the list, in turn."""

    def __init__(self, answers: list[tuple[str, str]]) -> None:
        self.answers, self.calls = answers, []

    async def execute(self, step, step_index, context, resolved_inputs):
        self.calls.append((step.task_id, resolved_inputs))
        tool, description = self.answers[len(self.calls) - 1]
        return (f"The flow:\n\n````markdown\n{BUILT_FLOW.format(tool=tool)}````\n\nIts task:\n\n"
                f"```markdown\n{BUILT_TASK.format(description=description)}```\n")


@pytest.mark.parametrize("answers, corrections, still", [
    ([("split_text", '"Sorts a part"')], 0, 0),
    # The ': ' in the description the flow quotes itself: one correction for the tool name
    ([("split_txt", "Sorts a part: todo or later"), ("split_text", "Sorts a part: todo or later")], 1, 0),
    ([("split_txt", '"x"')] * 3, 2, 1),
])
def test_build_a_flow_corrects_its_draft_until_the_check_passes(project, answers, corrections, still):
    flow = load(project, "vaf_build_flow")
    executor, agent = FlowExecutorService(), BuilderAgent(answers)
    executor.register_custom_handler(StepType.AGENT, agent)
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s",
                       inputs=start_inputs(flow, {"request": "Split a text and sort each part"}))

    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error
    assert [task for task, _ in agent.calls] == ["vaf_draft_flow"] + ["vaf_correct_flow"] * corrections
    # Every call gets the project's building blocks: names and arguments to take, not to guess
    assert all("imap_move_email(email_ids*, target_folder*" in sent["building_blocks"] for _, sent in agent.calls)
    if corrections:
        # A correction gets only the last draft and its problems
        _, sent = agent.calls[1]
        assert "split_txt" in sent["draft"] and "Did you mean 'split_text'?" in sent["problems"]
        if not answers[0][1].startswith('"'):
            assert "does not load" not in sent["problems"]
            assert "Put the value of 'description' in the file 'sort_part' in quotes" in sent["problems"]
            assert 'description: "Sorts a part: todo or later"' in sent["draft"]
    result = run.results["result"]
    assert result.startswith("````markdown\n---\nname: Split and sort") and "name: sort_part" in result
    if still:
        assert f"After two corrections the check still finds {still} error(s)" in result
    elif answers[-1][1].startswith('"'):
        assert "The check finds no problems." in result
    else:
        # The quotes the flow put in are named as a hint, and the files have them
        assert "The check finds no errors, 1 hint(s)" in result and 'description: "Sorts a part: todo' in result


class AgentWritingBuilder(BaseStepHandler):
    """vaf_builder that writes a text-only agent for the sorting step."""

    async def execute(self, step, step_index, context, resolved_inputs):
        flow = BUILT_FLOW.format(tool="split_text").replace("agent_id: vaf_default", "agent_id: part_sorter")
        agent = "---\nname: part_sorter\nmodel: default\nmax_tool_turns: 0\n---\nYou sort one part of a text.\n"
        return (f"````markdown\n{flow}````\n\n```markdown\n{BUILT_TASK.format(description='Sorts')}```\n\n"
                f"```markdown\n{agent}```\n")


def test_build_a_flow_gets_the_name_of_a_new_flow(project):
    """A new, empty flow created as 'Besprechung' and built beside it: the
    builder named it meeting_tasks, and taking it over made a second flow."""
    flow = load(project, "vaf_build_flow")
    executor, agent = FlowExecutorService(), BuilderAgent([("split_txt", '"x"')] * 3)
    executor.register_custom_handler(StepType.AGENT, agent)
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s", inputs=start_inputs(
        flow, {"request": "Split a text and sort each part", "flow_name": "Besprechung"}))
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error
    assert [sent["flow_name"] for _, sent in agent.calls] == ["Besprechung"] * 3


def test_a_new_flow_keeps_its_name_when_the_builder_names_it_otherwise():
    from visual_agent_forge.frontend.components.definition_text import name_of, with_name

    text = "---\nname: meeting_tasks\nsteps:\n  - id: a\n    name: inner\n---\n\n# Meeting\n"
    assert with_name(text, "Besprechung") == text.replace("name: meeting_tasks", "name: Besprechung")
    assert name_of(with_name(text, "Aufgaben: Besprechung")) == "Aufgaben: Besprechung"
    assert with_name("no frontmatter", "x") == "no frontmatter"


def test_build_a_flow_brings_a_new_agent_along(project):
    flow = load(project, "vaf_build_flow")
    executor = FlowExecutorService()
    executor.register_custom_handler(StepType.AGENT, AgentWritingBuilder())
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s",
                       inputs=start_inputs(flow, {"request": "Split a text and sort each part"}))
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error
    assert run.results["check_1"]["errors"] == 0  # the new agent counts: no correction
    result = run.results["result"]
    assert "name: part_sorter" in result and "The check finds no problems." in result


def test_build_a_flow_ends_with_the_design_checklist(project):
    flow = load(project, "vaf_build_flow")
    executor = FlowExecutorService()
    executor.register_custom_handler(StepType.AGENT, AgentWritingBuilder())
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s",
                       inputs=start_inputs(flow, {"request": "Split a text and sort each part"}))
    asyncio.run(executor.execute(run, flow, project))
    review = run.results["result"].split("**Before you save: the design**")[1]
    # The steps as facts: what runs on a model and with how many tools
    assert "- `parts`: tool `split_text`, no model" in review
    assert f"- `sort`: model: agent `part_sorter` ({settings.DEFAULT_MODEL}, no tools), task `sort_part`" in review
    assert "- A model only where judgment is needed" in review


class ReviewingBuilder(AgentWritingBuilder):
    """The builder as above; vaf_flow_reviewer answers two of the questions."""

    def __init__(self) -> None:
        self.review_inputs = None

    async def execute(self, step, step_index, context, resolved_inputs):
        if step.task_id != "vaf_review_flow":
            return await super().execute(step, step_index, context, resolved_inputs)
        self.review_inputs = resolved_inputs
        return {"answers": [
            {"question": 1, "verdict": "ok", "reason": "Splitting is a tool step."},
            {"question": 3, "verdict": "concern", "reason": "`sort` runs per part; the request says per text."},
            {"question": "x", "verdict": "ok", "reason": "an unnumbered answer is left out"},
        ]}


@pytest.mark.parametrize("on", [True, False])
def test_build_a_flow_with_the_design_review_as_an_option(project, on):
    flow = load(project, "vaf_build_flow")
    executor, agent = FlowExecutorService(), ReviewingBuilder()
    executor.register_custom_handler(StepType.AGENT, agent)
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s",
                       inputs=start_inputs(flow, {"request": "Split a text and sort each part",
                                                 "design_review": on}))
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error
    review = run.results["result"].split("**Before you save: the design**")[1]
    if not on:
        assert agent.review_inputs is None and "vaf_flow_reviewer" not in review
        return
    # The reviewer sees what the person sees: the request, the outline, the files, the numbered questions
    sent = agent.review_inputs
    assert sent["request"] == "Split a text and sort each part"
    assert f"- `sort`: model: agent `part_sorter` ({settings.DEFAULT_MODEL}, no tools), task `sort_part`" in sent["outline"]
    assert "name: part_sorter" in sent["files"] and "name: sort_part" in sent["files"]
    assert sent["questions"].startswith("1. A model only where judgment is needed")
    # What the flow's tools give, so the reviewer does not guess it
    assert sent["tools"].startswith("split_text: {parts: [{nr, text, words}]")
    assert "- A model only where judgment is needed" in review and "  ✓ *Splitting is a tool step.*" in review
    assert "  ⚠ *`sort` runs per part; the request says per text.*" in review
    # The concerns stand on top too, under the check's result
    top = run.results["result"].split("**Before you save: the design**")[0]
    assert "**Design review: 1 concern(s)**" in top and "- ⚠ `sort` runs per part" in top
    assert "unnumbered" not in review


def test_build_a_flow_tries_the_draft_on_example_inputs(project):
    """The builder names the inputs after the example, and the check runs
    the draft on it: a script that trips over the real data is a problem
    for the correction, which gets the example too."""
    script = ("\n```python\ndef first(parts):\n    return parts[0]['missing']\n```\n")

    class TrippingBuilder(BuilderAgent):
        async def execute(self, step, step_index, context, resolved_inputs):
            self.calls.append((step.task_id, resolved_inputs))
            flow = BUILT_FLOW.format(tool="split_text").replace(
                "  - id: sort\n", "  - id: pick\n    type: script\n    script: first\n    inputs:\n"
                "      parts: \"{{ steps.parts.parts }}\"\n  - id: sort\n").replace("---\n", "", 1)
            flow = "---\n" + flow.rstrip().removesuffix("---") + "---\n" + script
            return (f"````markdown\n{flow}````\n\n```markdown\n{BUILT_TASK.format(description='Sorts')}```\n")

    flow = load(project, "vaf_build_flow")
    executor, agent = FlowExecutorService(), TrippingBuilder([])
    executor.register_custom_handler(StepType.AGENT, agent)
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s", inputs=start_inputs(flow, {
        "request": "Split a text and sort each part", "example_inputs": "text: One. Two."}))
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error
    assert agent.calls[0][1]["example_inputs"] == "text: One. Two."
    check = run.results["check_1"]
    assert check["errors"] == 1 and "Trial run with the example inputs: step 'pick' failed" in check["report"]
    task, sent = agent.calls[1]
    assert task == "vaf_correct_flow" and "missing" in sent["problems"] and sent["example_inputs"]


def test_summarize_document_skips_reference_lists_and_can_leave_out_the_parts(project):
    """The real run of Synthesize documents: 3 of 13 parts of a paper were
    its reference list, and the dossier got every document's part by part
    as well (fine for 4 PDFs, too much for 15). A Project Gutenberg
    e-book's license is no content either."""
    from visual_agent_forge.backend.core.database import get_session_by_path
    from visual_agent_forge.backend.models import ChunkModel

    with get_session_by_path(project.db_path) as db:
        for index, header in enumerate(["Paper > Intro", "Paper > Results", "Paper > References", "Paper > References",
                                        "Book > THE FULL PROJECT GUTENBERG™ LICENSE"]):
            db.add(ChunkModel(file_path="paper.pdf", chunk_index=index, header_path=header, content=f"Text {index}."))
        db.commit()
    flow = load(project, "summarize_document")
    executor, agent = FlowExecutorService(), SummaryAgent()
    executor.register_custom_handler(StepType.AGENT, agent)
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s", inputs=start_inputs(flow, {
        "file": "paper.pdf", "focus": "x", "portion": 1, "with_parts": False}))
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error
    sections = [c["section"] for c in agent.calls if "section" in c]
    assert sections == ["Paper > Intro", "Paper > Results"]
    assert run.results["report"] == "# paper.pdf\n\nIn short: a test document."


class DossierAgent(SummaryAgent):
    """The dossier cites a number of the summaries, one that is in none, and
    a file that is no source."""

    async def execute(self, step, step_index, context, resolved_inputs):
        if step.task_id == "summarize_section":
            return await super().execute(step, step_index, context, resolved_inputs)
        self.calls.append(resolved_inputs)
        if step.task_id == "combine_summaries":
            return "## In short\n\nCalling and job crafting, r = 0.16 in 2 studies."
        return "# Dossier\n\n- r = 0,16 (a.pdf)\n- 52.4 % (a.pdf, c.pdf)"


def test_synthesize_documents_writes_and_checks_the_dossier(project):
    """A sub-flow per document, only its overview back; a document that
    is not indexed is named in the sources, not left out silently; code
    checks the dossier's numbers and citations."""
    from pathlib import Path

    from visual_agent_forge.backend.core.database import get_session_by_path
    from visual_agent_forge.backend.models import ChunkModel

    folder = Path(project.knowledge_dir) / "papers"
    folder.mkdir(parents=True)
    for name in ("a.pdf", "b.pdf", "notes.txt"):
        (folder / name).write_bytes(b"%PDF")
    with get_session_by_path(project.db_path) as db:
        for index, header in enumerate(["A > Intro", "A > Results"]):
            db.add(ChunkModel(file_path="papers/a.pdf", chunk_index=index, header_path=header, content="Text."))
        db.commit()

    flow = load(project, "synthesize_documents")
    executor, agent = FlowExecutorService(), DossierAgent()
    executor.register_custom_handler(StepType.AGENT, agent)
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s", inputs=start_inputs(flow, {
        "folder": "papers", "focus": "What do they find?", "pattern": "*.pdf"}))
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.COMPLETED, run.error

    sources = run.results["sources"]
    # The file name is the only heading above the overview
    # The overview's headings under the file name's
    assert sources.startswith("## a.pdf\n\n### In short\n\nCalling and job crafting")
    assert "Part by part" not in sources and "knowledge/papers" not in sources  # with_parts: false
    assert "## b.pdf\n\n_(Not summarized:" in sources and "notes.txt" not in sources
    assert agent.calls[-1] == {"focus": "What do they find?", "sources": sources}

    report = run.results["report"]
    check = report.split("## Check (by code, no model)")[1]
    assert report.startswith("# Dossier\n\n- r = 0,16 (a.pdf)")
    assert "Every summarized source is cited." in check
    assert "Not summarized, so not in the dossier: b.pdf" in check
    assert "Cited, but no source of this run: c.pdf" in check
    # 0,16 is the summary's 0.16; 52.4 is in none
    assert "Numbers in no summary (check them): 52.4" in check


class SourceTools(BaseStepHandler):
    """websearch, openalex_search, scrape_website, knowledge_list_files and
    knowledge_add without the network; `known` the URLs already taken,
    `waiting` those with a placeholder, `fail` those knowledge_add cannot load."""

    PAGES = {"https://a.org/long": "A" * 2500, "https://b.org/short": "abstract only",
             "https://c.org/off": "C" * 3000, "https://arxiv.org/pdf/1.pdf": "P" * 4000}

    def __init__(self, known=(), waiting=(), fail=()) -> None:
        self.added: list[dict] = []
        self.calls: list[str] = []
        self.known, self.waiting, self.fail = list(known), list(waiting), set(fail)

    async def execute(self, step, step_index, context, resolved_inputs):
        self.calls.append(step.tool)
        if step.tool == "knowledge_list_files":
            return {"folder": "", "files": [{"path": f"web/{i}.md", "status": "indexed", "source": url}
                                            for i, url in enumerate(self.known)],
                    "not_loaded": [{"url": url, "folder": "sources", "title": None, "error": "403"}
                                   for url in self.waiting]}
        if step.tool == "openalex_search":
            return {"total": 2, "results": [
                {"title": "A paper", "pdf_url": "https://arxiv.org/pdf/1.pdf", "url": "https://openalex.org/W1"},
                {"title": "Only a page", "pdf_url": None, "url": "https://a.org/long/"}]}
        if step.tool == "websearch":
            urls = ["https://a.org/long", "https://b.org/short", "https://dead.org"]
            if resolved_inputs["query"] == "second":
                urls = ["https://a.org/long", "https://c.org/off"]  # a.org twice: one candidate
            return {"results": [{"title": u.split("/")[2], "url": u, "snippet": ""} for u in urls]}
        if step.tool == "scrape_website":
            if resolved_inputs["url"] not in self.PAGES:
                raise RuntimeError("404")
            return self.PAGES[resolved_inputs["url"]]
        self.added.append(resolved_inputs)  # knowledge_add
        if resolved_inputs["source"] in self.fail:
            raise RuntimeError("403 Forbidden · A placeholder waits in knowledge/sources: …")
        return {"path": f"sources/{len(self.added)}.md", "title": None, "replaced": False, "indexing": True}


class Rater(BaseStepHandler):
    async def execute(self, step, step_index, context, resolved_inputs):
        if step.task_id == "paper_queries":
            return {"queries": ['"career calling"', "calling work meaning"]}
        if resolved_inputs["url"] == "https://c.org/off":
            raise RuntimeError("no JSON in the answer")
        return {"useful": True, "kind": "article", "title": "Long A", "reason": "On the topic."}


def test_collect_sources_rates_and_adds_only_what_you_keep(project):
    """Duplicates merged, a dead link and a short page dropped, a failed
    rating shown (not useful) instead of ending the run, the review's keep
    pre-filled with the useful pages, only kept URLs added."""
    flow = load(project, "collect_sources")
    executor, tools = FlowExecutorService(), SourceTools()
    executor.register_custom_handler(StepType.TOOL, tools)
    executor.register_custom_handler(StepType.AGENT, Rater())
    run = FlowRunState(execution_id="r", flow_id=flow.id, session_id="s", inputs=start_inputs(flow, {
        "topic": "calling", "queries": ["first", "second"]}))
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.AWAITING_INPUT, run.error

    assert [c["url"] for c in run.results["candidates"]["candidates"]] == [
        "https://a.org/long", "https://b.org/short", "https://dead.org", "https://c.org/off"]
    assert [s["url"] for s in run.results["sources"]] == ["https://a.org/long", "https://c.org/off"]
    rows = run.results["rows"]
    assert rows[0] == {"url": "https://a.org/long", "title": "Long A", "kind": "article",
                       "reason": "On the topic.", "useful": True, "value": "https://a.org/long",
                       "label": "**[Long A](https://a.org/long)** · a.org · article · rated useful  \n"
                                "On the topic."}
    assert rows[1]["useful"] is False and rows[1]["reason"].startswith("(not rated:")
    request = run.steps["review"].request
    keep = [f for f in request["form"] if f["name"] == "keep"][0]
    # One row to tick per source, the useful ones ticked
    assert keep["type"] == "checklist" and keep["default"] == ["https://a.org/long"]
    assert [item["value"] for item in keep["items"]] == ["https://a.org/long", "https://c.org/off"]

    answer_review(executor, run, flow, project, "review", {"keep": ["https://a.org/long"], "folder": "sources"})
    assert tools.added == [{"source": "https://a.org/long", "folder": "sources", "placeholder_if_failed": True,
                            "title": "Long A"}]
    assert run.results["summary"] == "Added 1 of 1 sources to knowledge/sources."


def test_synthesize_documents_passes_the_part_size_on(project):
    """The part size was fixed at Summarize a document's 18 chunks: it is
    the dossier flow's own input now, with the same default and a help
    text, and goes to every document's sub-flow."""
    flow = load(project, "synthesize_documents")
    portion = next(i for i in flow.inputs if i.name == "portion")
    sub = next(i for i in load(project, "summarize_document").inputs if i.name == "portion")
    assert portion.default == sub.default == 18 and not portion.required
    assert "context" in portion.description
    text = (project.flows_dir / "synthesize_documents.md").read_text(encoding="utf-8")
    assert 'portion: "{{ inputs.portion }}"' in text


def test_check_dossier_reads_file_names_with_other_hyphens(project):
    """gpt-oss:20b wrote every file name with U+2011: the check found none
    cited and took parts of the names for numbers no summary has."""
    import re as _re

    text = (project.flows_dir / "synthesize_documents.md").read_text(encoding="utf-8")
    code = text.split("```python", 1)[1].split("```", 1)[0]
    scope: dict = {}
    exec(compile(code, "synthesize_documents", "exec"), scope)
    dossier = "- r = 0,16 (fpsyg\u201111\u2011552828.pdf)"
    report = scope["check_dossier"](dossier, "## fpsyg-11-552828.pdf\n\nr = 0.16", ["k/fpsyg-11-552828.pdf"], ["x"])
    assert report.startswith(dossier)  # shown as written
    assert "Every summarized source is cited." in report and "All 1 numbers are in the summaries." in report
    assert not _re.search("Cited, but no source|Numbers in no summary", report)
    # With think: medium it left out the end of the names: still cited
    short = scope["check_dossier"]("r = 0,16 (fpsyg\u201111\u2011552828), (behavsci\u201113\u201100684)",
                                   "r = 0.16", ["k/fpsyg-11-552828.pdf", "k/behavsci-13-00684-with-cover.pdf"],
                                   ["x", "y"])
    assert "Every summarized source is cited." in short and "All 1 numbers are in the summaries." in short


def test_check_dossier_takes_a_date_as_one_value(project):
    """qwen4 wrote 2024-12-06 for a source's "December 6, 2024": the check
    reported "06" as a number in no summary."""
    text = (project.flows_dir / "synthesize_documents.md").read_text(encoding="utf-8")
    code = text.split("```python", 1)[1].split("```", 1)[0]
    scope: dict = {}
    exec(compile(code, "synthesize_documents", "exec"), scope)
    check = scope["check_dossier"]
    found = check("Since 2024-12-06 Ollama takes a schema (a.md).", "## a.md\n\nDecember 6, 2024: schemas.",
                  ["k/a.md"], ["x"])
    assert "Numbers in no summary" not in found and "All 1 numbers are in the summaries." in found
    german = check("Seit dem 6. Dezember 2024 (a.md).", "## a.md\n\nDecember 6, 2024", ["k/a.md"], ["x"])
    assert "Numbers in no summary" not in german
    # Another day is still reported, as one date, not as its pieces
    other = check("Since 2024-12-07 (a.md).", "## a.md\n\nDecember 6, 2024", ["k/a.md"], ["x"])
    assert "Numbers in no summary (check them): 2024-12-07" in other


def test_check_dossier_looks_quotes_up_in_the_sources(project):
    """qwen4 wrote most overviews in German for English pages, and the
    dossier quoted its translation ("der eigentliche Prompt-Hebel") as the
    page's words: the check looks every quote up in the knowledge base."""
    text = (project.flows_dir / "synthesize_documents.md").read_text(encoding="utf-8")
    code = text.split("```python", 1)[1].split("```", 1)[0]
    scope: dict = {}
    exec(compile(code, "synthesize_documents", "exec"), scope)
    name = "Function calling and structured JSON outputs with Ollama.md"
    other = "Tool Calling Breaks After a Few Turns.md"
    dossier = (f'One source names descriptions "der eigentliche Prompt-Hebel der Modelle" [{name}].\n'
               f'"The training signal is stronger than your system prompt. Always." [{other}]\n'
               f'Rules stated "twice emphatically" and `"a quoted code string here"` [{other}]\n'
               f'It says \u201cevery LLM \u2026 format baked into its weights\u201d [{other}].')
    quotes = scope["dossier_quotes"](dossier, [f"knowledge/p/{name}", f"knowledge/p/{other}"])
    assert [q["text"] for q in quotes] == [
        "der eigentliche Prompt-Hebel der Modelle", "The training signal is stronger than your system prompt. Always",
        "format baked into its weights"]  # terms of two words, code and a short piece are left out
    # Searched in the file it is cited for
    assert [q["scope"] for q in quotes] == [f"knowledge/p/{name}", f"knowledge/p/{other}", f"knowledge/p/{other}"]
    loose = scope["dossier_quotes"]('As "it depends on the family" says.', [f"knowledge/p/{name}"])
    assert loose == [{"text": "it depends on the family", "files": [], "scope": "knowledge/p"}]  # no file: the folder
    both = scope["dossier_quotes"](f'"a b c" [{name}, {other}]', [f"knowledge/p/{name}", f"knowledge/p/{other}"])
    assert [q["scope"] for q in both] == [f"knowledge/p/{name}", f"knowledge/p/{other}"]  # one search per file

    page = ("Every LLM has a tool calling **format baked into its weights** during training. "
            "The training signal is stronger than your system\nprompt. Always.")
    hits = [{"hits": [{"file": f"p/{name}", "text": "Function descriptions are the real lever."}]},
            {"hits": [{"file": f"p/{other}", "text": page}]},
            {"hits": []}]  # the search in its file found nothing
    args = (dossier, "## x", [f"k/{name}", f"k/{other}"], ["x", "y"], quotes)
    report = scope["check_dossier"](*args, hits)
    assert (f'Quotes in no source text (check them): "der eigentliche Prompt-Hebel der Modelle" ({name}); '
            f'"format baked into its weights" ({other})') in report
    hits[2] = {"hits": [{"file": f"p/{other}", "text": page}]}
    hits[0] = {"error": "search failed"}  # a failed search: reported, not passed
    report = scope["check_dossier"](*args, hits)
    assert f'Quotes in no source text (check them): "der eigentliche Prompt-Hebel der Modelle" ({name})' in report
    hits[0] = {"hits": [{"file": f"p/{name}", "text": "... der eigentliche Prompt-Hebel der Modelle ..."}]}
    assert "All 3 quotes are in the sources' text." in scope["check_dossier"](*args, hits)
    # A quote cited for two files: found when one of them holds it
    two = scope["check_dossier"](f'"a b c" [{name}, {other}]', "## x", [f"k/{name}", f"k/{other}"], ["x", "y"],
                                 both, [{"hits": []}, {"hits": [{"text": "x a b c y"}]}])
    assert "All 1 quotes are in the sources' text." in two
    check = scope["check_dossier"]("Nothing quoted (a.md).", "## a.md", ["k/a.md"], ["x"], [], [])
    assert "Quotes in no source" not in check and "quotes are in" not in check


def test_synthesize_documents_searches_each_quote_in_its_folder(project):
    flow = load(project, "synthesize_documents")
    text = (project.flows_dir / "synthesize_documents.md").read_text(encoding="utf-8")
    loop = text.split("- id: quote_hits", 1)[1].split("- id: report", 1)[0]
    assert "on_error: collect" in loop and "tool: knowledge_search" in loop
    assert "query: \"{{ quote.text }}\"" in loop
    assert "sub_path: \"{{ quote.scope }}\"" in loop
    assert [s.id for s in flow.steps][-3:] == ["quotes", "quote_hits", "report"]


def test_check_dossier_with_page_titles_and_the_sources_not_used(project):
    """Collect sources names pages after their titles (spaces, commas): the
    check took the ends of such names for unknown files ("5ms.ch.md",
    "willst.md"). A source not cited is fine when the last section names it
    with a reason; one neither cited nor named is reported."""
    text = (project.flows_dir / "synthesize_documents.md").read_text(encoding="utf-8")
    code = text.split("```python", 1)[1].split("```", 1)[0]
    scope: dict = {}
    exec(compile(code, "synthesize_documents", "exec"), scope)
    names = ["Die Berufung finden und glücklich arbeiten - 5ms.ch.md",
             "Traumdeutung Karriere- Erfolg, Aufstieg & Verantwortung.md",
             "Finding your vocation- 11 tips on how to make it happen.md",
             "7 questions to find a more aligned career path.md"]
    dossier = ("# Dossier\n\n## Was Berufung ist\n\nBerufung ist mehr als ein Beruf "
               "[#Die Berufung finden und glücklich arbeiten - 5ms.ch.md, Ein ausgedachter Titel.md].\n\n"
               "## Nicht verwendete Quellen\n\n"
               "- [Traumdeutung Karriere- Erfolg, Aufstieg & Verantwortung.md]: Traumdeutung passt nicht zur Frage.\n")
    report = scope["check_dossier"](dossier, "x", [f"k/{n}" for n in names], ["a"] * 4)
    check = report.split("## Check (by code, no model)")[1]
    assert ("- Neither cited nor named with a reason: Finding your vocation- 11 tips on how to make it happen.md, "
            "7 questions to find a more aligned career path.md") in check
    assert ("- Not cited, named in the last section (its reason is there): "
            "Traumdeutung Karriere- Erfolg, Aufstieg & Verantwortung.md") in check
    # Only the name that is no source, whole; no ends of real names
    assert "- Cited, but no source of this run: Ein ausgedachter Titel.md" in check
    # A title with an en dash, cited in backticks: cited
    dashed = "How to find your calling- 5 ways \u2013 The Coach Space.md"
    other = scope["check_dossier"](f"# D\n\n## A\n\nText [`{dashed}`].\n\n## Nicht verwendete Quellen\n\nAlle zitiert.", "x", [f"k/{dashed}"], ["a"])
    assert "Every summarized source is cited." in other and "Cited, but no source" not in other
    assert "5ms.ch.md," not in check.split("Cited, but no source")[1]


def test_check_dossier_finds_a_source_cited_and_listed_as_not_used_and_a_made_up_one(project):
    """qwen3.8 listed sources it cited above under "not used", with reasons
    that contradict the text, and cited "[General Reasoning/Extraction
    Rule]", which is no file: the check said nothing about either."""
    text = (project.flows_dir / "synthesize_documents.md").read_text(encoding="utf-8")
    code = text.split("```python", 1)[1].split("```", 1)[0]
    scope: dict = {}
    exec(compile(code, "synthesize_documents", "exec"), scope)
    names = ["Function calling and tool use with Gemma 4 - Gemma Docs.md", "Qwen3-0.6B · Hugging Face.md",
             "Structured outputs · Ollama Blog.md"]
    dossier = ("# Dossier\n\n## Tools\n\n* Google style docstrings "
               "[Function calling and tool use with Gemma 4 - Gemma Docs.md].\n"
               "* Thinking off for extraction [General Reasoning/Extraction Rule].\n"
               "* Example: `System: [ROLE] answers [one concrete task]` [Qwen3-0.6B · Hugging Face.md].\n\n"
               "## Sources not used\n\n"
               "* [Function calling and tool use with Gemma 4 - Gemma Docs.md] - Does not address Gemma 3/4.\n"
               "* [Structured outputs · Ollama Blog.md] - Off the question.\n")
    check = scope["check_dossier"](dossier, "x", [f"k/{n}" for n in names], ["a"] * 3).split(
        "## Check (by code, no model)")[1]
    assert ("- Cited above and also named as not used: "
            "Function calling and tool use with Gemma 4 - Gemma Docs.md") in check
    assert "- Cited as a source, but no file name: General Reasoning/Extraction Rule" in check
    # Placeholders in code, the sources' own names: no findings
    assert "ROLE" not in check and "one concrete task" not in check
    assert "Not cited, named in the last section (its reason is there): Structured outputs" in check


def test_a_helper_inside_a_function_is_no_script(project, caplog):
    """summarize_document's is_list (inside content_windows) was taken for a
    script of its own: a warning on every load of the flows."""
    import logging

    with caplog.at_level(logging.WARNING):
        load(project, "summarize_document")
    assert "is_list" not in caplog.text


def test_the_summarizer_tasks_name_the_language_of_the_text():
    """Der kranke Hölderlin (German) came back in English: the tasks are
    English, and the agent's rule "the language of the text" lost against
    them. Each task says it now, beside the text."""
    tasks = settings.TEMPLATES_DIR / "tasks"
    assert "in the language of the text below" in (tasks / "summarize_section.md").read_text(encoding="utf-8")
    assert "in the language of the\nsummaries" in (tasks / "combine_summaries.md").read_text(encoding="utf-8")


def test_the_summarizer_tasks_take_a_piece_of_a_comparing_focus():
    """A focus that compares three models ("where do Qwen, Gemma and Mistral
    differ?") made 29 of 36 part summaries say "nothing on the focus":
    each document is about one model. The tasks say that a piece counts."""
    tasks = settings.TEMPLATES_DIR / "tasks"
    section = (tasks / "summarize_section.md").read_text(encoding="utf-8")
    assert "summarize\n  what this part says on any piece of it" in section
    # A fixed line to give, not a rule to copy: two parts wrote the rule back word for word
    assert "Only when the part touches no piece of\n  the focus, answer with the single line: Nothing on the focus." in section
    # The overview starts with what is there: an opening "does not contain" made the
    # dossier set aside pages whose overview had content
    combine = (tasks / "combine_summaries.md").read_text(encoding="utf-8")
    assert "Start with what the document says" in combine and "the last sentence says which part" in combine


def test_the_dossier_task_names_the_english_headings():
    """'The names below say what a part holds, not what its heading is
    called' plus four times 'in the language of the question' made English
    questions get French or Spanish headings ("Fuentes no utilizadas")."""
    task = (settings.TEMPLATES_DIR / "tasks" / "write_dossier.md").read_text(encoding="utf-8")
    assert "For a question in\nEnglish they are: Contradictions, Open questions, Sources not used" in task
    assert "not what its\nheading is called" not in task and "heading in the language of the question" not in task
