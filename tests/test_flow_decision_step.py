"""Decision steps: questions about a state answered with probabilities by
Ollama's System One endpoint (replaced here: no Ollama); the result per
question, routing on it with a condition, the schema and the check."""

import asyncio

import ollama
import pytest

from flow_helpers import make_project
from visual_agent_forge.backend.services.flows.flow_check_service import check_flow
from visual_agent_forge.backend.services.flows.flow_executor_service import FlowExecutorService
from visual_agent_forge.backend.services.flows.step_handlers import decision_handler
from visual_agent_forge.config import settings
from visual_agent_forge.schemas.flow_runs import FlowRunState, FlowRunStatus
from visual_agent_forge.schemas.flows import DecisionQuestion, FlowConfig, FlowStep

TRIAGE = {
    "id": "triage", "type": "decision",
    "state": "{{ inputs.ticket }}",
    "questions": {
        "team": {"type": "choice", "instructions": "Which team handles '{{ inputs.ticket }}'?",
                 "criteria": {"billing": "Payments and refunds", "technical": "Software errors"}},
        "urgent": {"type": "yes_no", "instructions": "Is it urgent?", "criteria": {"yes": "Customers blocked"}},
        "impact": {"type": "score", "instructions": "How many are affected?",
                   "criteria": ["one person", "a team", "everyone"]},
    },
}
ROUTE = {
    "id": "route", "type": "condition",
    "condition": "steps.triage.team.choice == 'technical' and steps.triage.team.confidence > 0.7",
    "then": [{"id": "page", "type": "tool", "tool": "calculator", "inputs": {"expression": "1 + 1"}}],
    "else": [{"id": "queue", "type": "tool", "tool": "calculator", "inputs": {"expression": "2 + 2"}}],
}


class FakeSystemOne:
    def __init__(self, team="technical", confidence=0.9):
        self.calls = []
        self.team, self.confidence = team, confidence

    def __call__(self, model, state, questions, keep_alive=None):
        self.calls.append({"model": model, "state": state, "questions": questions})
        other = "billing" if self.team == "technical" else "technical"
        return ollama.SystemOneResponse(
            model=model,
            answers={
                "team": {"type": "choice", "choice": self.team, "confidence": self.confidence,
                         "probabilities": {self.team: 0.95, other: 0.05}},
                "urgent": {"type": "noul", "noul": 0.81},
                "impact": {"type": "score", "score": 1.6, "legend": {"0": "one person", "1": "a team", "2": "everyone"},
                           "probabilities": {"0": 0.1, "1": 0.2, "2": 0.7}, "confidence": 0.5},
            },
            usage={"input_tokens": 120, "output_tokens": 0},
        )


@pytest.fixture
def project(tmp_path):
    project = make_project(tmp_path)
    project.ensure_directories()
    return project


def run(project, *steps, inputs=None):
    flow = FlowConfig.model_validate({"id": "support", "name": "Support", "steps": list(steps)})
    state = FlowRunState(execution_id="run-1", flow_id=flow.id, session_id="s1", inputs=inputs or {})
    asyncio.run(FlowExecutorService().execute(state, flow, project))
    return state


def test_answers_with_probabilities_and_a_condition_routes_on_them(project, monkeypatch):
    fake = FakeSystemOne()
    monkeypatch.setattr(decision_handler.ollama, "systemone", fake)
    state = run(project, TRIAGE, ROUTE, inputs={"ticket": "Checkout returns 500 since 9am"})
    assert state.status is FlowRunStatus.COMPLETED, state.error
    assert state.results["triage"] == {
        "team": {"choice": "technical", "probability": 0.95, "confidence": 0.9,
                 "probabilities": {"technical": 0.95, "billing": 0.05}},
        "urgent": {"yes": True, "probability": 0.81, "confidence": 0.2985},
        "impact": {"score": 1.6, "level": "everyone", "confidence": 0.5,
                   "probabilities": {"one person": 0.1, "a team": 0.2, "everyone": 0.7}},
    }
    assert state.results["route"] == "Result: 2"  # sure enough: the 'then' branch (1 + 1)

    [call] = fake.calls
    assert call["model"] == settings.DECISION_MODEL and call["state"] == "Checkout returns 500 since 9am"
    assert call["questions"]["team"] == {
        "type": "choice", "instructions": "Which team handles 'Checkout returns 500 since 9am'?",
        "criteria": {"billing": "Payments and refunds", "technical": "Software errors"}}
    assert call["questions"]["urgent"] == {"type": "noul", "instructions": "Is it urgent?",
                                           "criteria": {"true": "Customers blocked", "false": "no"}}
    assert call["questions"]["impact"]["criteria"] == ["one person", "a team", "everyone"]


def test_decision_and_tool_steps_are_turns_of_the_session(project, monkeypatch):
    """The Workbench shows a flow run's session whole: a decision and a tool
    step are kept there like a script step (what was asked, the answers)."""
    from visual_agent_forge.backend.core.database import get_session_by_path
    from visual_agent_forge.backend.services.db_services import get_ui_session_history
    from visual_agent_forge.frontend.components.chat_ui.chat_ui_class import flow_step_message

    monkeypatch.setattr(decision_handler.ollama, "systemone", FakeSystemOne())
    state = run(project, TRIAGE, ROUTE, inputs={"ticket": "Checkout returns 500 since 9am"})
    assert state.status is FlowRunStatus.COMPLETED, state.error
    with get_session_by_path(project.db_path) as db:
        history = get_ui_session_history(db, session_id="s1", max_turns=0)
    shown = [flow_step_message(m["content"], m["steps"]) for m in history if m["role"] == "script"]
    assert [(s["kind"], s["name"]) for s in shown] == [("decision", "triage"), ("tool", "calculator")]
    decision, tool = shown
    assert decision["inputs"]["model"] == settings.DECISION_MODEL
    assert decision["inputs"]["state"] == "Checkout returns 500 since 9am" and "team" in decision["inputs"]["questions"]
    assert '"choice": "technical"' in decision["output"]
    assert tool["inputs"] == {"expression": "1 + 1"} and tool["output"] == "Result: 2"


def test_low_confidence_takes_the_other_branch_and_a_step_may_name_its_model(project, monkeypatch):
    fake = FakeSystemOne(confidence=0.4)
    monkeypatch.setattr(decision_handler.ollama, "systemone", fake)
    state = run(project, {**TRIAGE, "model": "nimble-large", "state": {"ticket": "{{ inputs.ticket }}", "plan": "pro"}},
                ROUTE, inputs={"ticket": "Refund missing"})
    assert state.status is FlowRunStatus.COMPLETED, state.error
    assert state.results["route"] == "Result: 4"  # not sure: the 'else' branch (2 + 2)
    assert fake.calls[0]["model"] == "nimble-large"
    assert fake.calls[0]["state"] == {"ticket": "Refund missing", "plan": "pro"}  # JSON stays JSON


@pytest.mark.parametrize("error, hint", [
    (ollama.ResponseError("model 'nimble' not found", 404), "ollama pull nimble"),
    (ollama.ResponseError("404 page not found", 404), "Ollama v0.35 or later"),
    (ConnectionError("Failed to connect to Ollama"), "Failed to connect"),
])
def test_failures_say_what_is_needed(project, monkeypatch, error, hint):
    def fail(**kwargs):
        raise error

    monkeypatch.setattr(decision_handler.ollama, "systemone", fail)
    state = run(project, TRIAGE, inputs={"ticket": "x"})
    assert state.status is FlowRunStatus.FAILED and hint in state.error, state.error
    assert "Decision step 'triage'" in state.error


@pytest.mark.parametrize("change, message", [
    ({"state": None}, "requires 'state'"),
    ({"questions": {}}, "requires 'questions'"),
    ({"questions": {"two words": {"type": "yes_no", "instructions": "?"}}}, "question names"),
    ({"questions": {"team": {"type": "choice", "instructions": "?", "criteria": ["only"]}}}, "2-26 options"),
    ({"questions": {"level": {"type": "score", "instructions": "?", "criteria": {"a": "b"}}}}, "2-26 descriptions"),
    ({"questions": {"ok": {"type": "yes_no", "instructions": "?", "criteria": {"maybe": "x"}}}}, "'yes' and 'no'"),
    ({"questions": {"ok": {"type": "yes_no", "instructions": " "}}}, "ask the question"),
    ({"questions": {"ok": {"type": "maybe", "instructions": "?"}}}, "choice"),
])
def test_the_schema_explains_wrong_questions(change, message):
    with pytest.raises(ValueError, match=message):
        FlowStep.model_validate({**TRIAGE, **change})


def test_choices_may_be_a_list_of_keys():
    question = DecisionQuestion(type="choice", instructions="Which?", criteria=["billing", "technical"])
    assert question.criteria == {"billing": None, "technical": None}


def test_the_check_knows_the_answers(project):
    route = {**ROUTE, "condition": "steps.triage.tem.choice == 'technical'"}
    flow = FlowConfig.model_validate({
        "id": "support", "name": "Support",
        "inputs": [{"name": "ticket", "type": "text"}],
        "steps": [{**TRIAGE, "state": "{{ inputs.tiket }}"}, route],
    })
    problems = [(p.severity, p.message) for p in check_flow(flow, project)]
    assert ("warning", "'tem' is not in the questions of step 'triage' (fields: impact, team, urgent). Did you mean 'team'?") in problems
    assert any(sev == "error" and "'tiket' is not declared" in msg for sev, msg in problems)


def test_the_editor_writes_valid_questions():
    from visual_agent_forge.frontend.components.flow_ui import flow_editor_model as editor
    from visual_agent_forge.frontend.components.frontmatter_document import FrontmatterDocument

    step = editor.new_step("decision", set(), previous_id="mail")
    assert step["id"] == "decide_1" and step["state"] == "{{ steps.mail }}"
    FlowStep.model_validate(step)  # the template is a valid step
    for kind in editor.DECISION_TYPES:
        DecisionQuestion.model_validate(editor.new_question(kind))

    assert editor.parse_criteria("choice", "billing: Payments and refunds\n\ntechnical\n") == {
        "billing": "Payments and refunds", "technical": None}
    assert editor.parse_criteria("score", "low\nhigh") == ["low", "high"]
    assert editor.parse_criteria("yes_no", "  ") is None
    assert editor.criteria_text("choice", {"billing": "Payments", "technical": None}) == "billing: Payments\ntechnical"
    assert editor.criteria_text("score", ["low", "high"]) == "low\nhigh"

    doc = FrontmatterDocument("---\nname: x\nsteps:\n  - id: mail\n    type: script\n    script: s\n---\n")
    doc.append(["steps"], {**TRIAGE, "id": "triage"})
    doc.append(["steps"], {"id": "next", "type": "script", "script": "s"})
    refs = [expr for _, expr in editor.available_references(doc, (2,))]
    assert "{{ steps.triage.team.choice }}" in refs and "{{ steps.triage.urgent.probability }}" in refs
    assert "{{ steps.triage.team.probability }}" in refs and "{{ steps.triage.urgent.confidence }}" in refs
    assert "{{ steps.triage.impact.level }}" in refs
    assert not editor.validate_flow(doc, "x").count


def test_yaml_yes_and_no_keys_stay_words():
    """`yes:` / `no:` are booleans in YAML; as criteria they are the words."""
    import yaml

    question = DecisionQuestion.model_validate(yaml.safe_load(
        "type: yes_no\ninstructions: Urgent?\ncriteria:\n  yes: Today\n  no: Later\n"))
    assert question.criteria == {"yes": "Today", "no": "Later"}
    choice = DecisionQuestion.model_validate(yaml.safe_load(
        "type: choice\ninstructions: Agree?\ncriteria: {yes: Agrees, no: Does not, maybe: Unsure}\n"))
    assert list(choice.criteria) == ["yes", "no", "maybe"]


def test_a_real_answer_of_nimble():
    """The answers System One gave for the double-charge message of
    'Triage a message' (2026-10-03), as the step result shows them."""
    team = DecisionQuestion(type="choice", instructions="Which team?",
                            criteria={"billing": "Payments", "support": "Problems", "sales": "Offers", "other": "Else"})
    mood = DecisionQuestion(type="score", instructions="Mood?", criteria=["angry", "annoyed", "neutral", "pleased"])
    answers = ollama.SystemOneResponse(model="nimble", answers={
        "team": {"type": "choice", "choice": "billing", "confidence": 0.8346,
                 "probabilities": {"billing": 0.9407, "support": 0.0586, "sales": 0.0002, "other": 0.0004}},
        "mood": {"type": "score", "score": 0.934, "confidence": 0.8181,
                 "legend": {"0": "angry", "1": "annoyed", "2": "neutral", "3": "pleased"},
                 "probabilities": {"0": 0.0672, "1": 0.9322, "2": 0.0004, "3": 0.0002}},
    }, usage={"input_tokens": 120, "output_tokens": 1}).answers
    assert decision_handler.result_of(team, answers["team"]) == {
        "choice": "billing", "probability": 0.9407, "confidence": 0.8346,
        "probabilities": {"billing": 0.9407, "support": 0.0586, "sales": 0.0002, "other": 0.0004}}
    assert decision_handler.result_of(mood, answers["mood"]) == {
        "score": 0.934, "level": "annoyed", "confidence": 0.8181,
        "probabilities": {"angry": 0.0672, "annoyed": 0.9322, "neutral": 0.0004, "pleased": 0.0002}}


def test_score_probabilities_keep_numbers_where_names_would_be_ambiguous():
    assert decision_handler.by_level({"0": 0.4, "1": 0.6}, ["ok", "ok"]) == {"0": 0.4, "1": 0.6}
    assert decision_handler.by_level({"0": 0.4, "7": 0.6}, ["low", "high"]) == {"low": 0.4, "7": 0.6}


def test_confidence_is_what_system_one_reports_and_yes_no_gets_it_too():
    """System One's confidence is 1 - normalised entropy (its answers for a
    clear and a vague message); yes_no answers get the same measure."""
    assert decision_handler.confidence_of([0.9407, 0.0586, 0.0002, 0.0004]) == pytest.approx(0.8346, abs=0.001)
    assert decision_handler.confidence_of([0.0709, 0.8427, 0.023, 0.0633]) == pytest.approx(0.5719, abs=0.001)
    assert decision_handler.confidence_of([0.114, 0.6498, 0.2304, 0.0058]) == pytest.approx(0.3538, abs=0.001)
    assert decision_handler.confidence_of([1.0, 0.0]) == 1.0 and decision_handler.confidence_of([0.5, 0.5]) == 0.0
    urgent = DecisionQuestion(type="yes_no", instructions="Urgent?")
    assert decision_handler.result_of(urgent, {"type": "noul", "noul": 0.96}) == {
        "yes": True, "probability": 0.96, "confidence": 0.7577}
    assert decision_handler.result_of(urgent, {"type": "noul", "noul": 0.5895})["confidence"] == 0.0232
