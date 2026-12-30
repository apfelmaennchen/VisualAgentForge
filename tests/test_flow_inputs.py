"""Declared flow inputs: the start form, validated at run start and by the check."""

import asyncio

import httpx
import pytest
from fastapi import FastAPI

from flow_helpers import EchoHandler, make_project
from test_flow_check import FLOW_OK, problems, project  # noqa: F401  (fixture)
from visual_agent_forge.backend.api.v1.endpoints import flows as flows_endpoint
from visual_agent_forge.backend.core.project_loader import get_current_project
from visual_agent_forge.backend.services.flows.flow_executor_service import FlowExecutorService
from visual_agent_forge.backend.services.flows.flow_run_manager import FlowRunManager
from visual_agent_forge.schemas.flows import StepType
from visual_agent_forge.schemas.forms import FormField, validate_form_values

FIELDS = [
    FormField(name="topics", type="list", description="One topic per line"),
    FormField(name="depth", type="number", default=2, required=False),
    FormField(name="tone", type="choice", options=["short", "long"], default="short"),
    FormField(name="notify", type="bool"),
    FormField(name="note", required=False),
]


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("tesa\nnivea\n\n", ["tesa", "nivea"]),
        ("tesa, nivea", ["tesa", "nivea"]),
        ('["tesa", "nivea, inc"]', ["tesa", "nivea, inc"]),
        (["tesa", " nivea "], ["tesa", "nivea"]),
        ("tesa", ["tesa"]),
    ],
)
def test_list_values(raw, expected):
    assert validate_form_values(FIELDS, {"topics": raw}, use_defaults=True)["topics"] == expected


def test_defaults_types_and_errors():
    values = validate_form_values(FIELDS, {"topics": "a", "depth": "3", "notify": "yes"}, use_defaults=True)
    assert values == {"topics": ["a"], "depth": 3, "tone": "short", "notify": True, "note": ""}
    assert validate_form_values(FIELDS, {"topics": "a"}, use_defaults=True)["depth"] == 2

    for bad, message in (
        ({}, "'topics' is required"),
        ({"topics": " , "}, "'topics' needs at least one item"),
        ({"topics": "a", "depth": "deep"}, "'depth' must be a number"),
        ({"topics": "a", "tone": "loud"}, "'tone' must be one of: short, long"),
        ({"topics": "a", "topcis": "x"}, "Unknown field(s): topcis"),
    ):
        with pytest.raises(ValueError, match=message.replace("(", r"\(").replace(")", r"\)")):
            validate_form_values(FIELDS, bad, use_defaults=True)


def test_hitl_answers_keep_their_rules():
    """A HITL form shows defaults pre-filled, so they are not applied again."""
    from visual_agent_forge.backend.services.flows.step_handlers.hitl_handler import validate_answer

    form = [{"name": "decision", "type": "choice", "options": ["approve", "rework"], "default": "approve"}]
    with pytest.raises(ValueError, match="'decision' is required"):
        validate_answer(form, {})
    assert validate_answer(form, {"decision": "rework"}) == {"decision": "rework"}


def test_buttons_answer_like_a_choice_and_only_in_review_forms():
    """A 'buttons' field: one send button per option, so one per form and
    none in the start form (it has its own Start button)."""
    from visual_agent_forge.backend.services.flows.step_handlers.hitl_handler import validate_answer
    from visual_agent_forge.schemas.flows import FlowConfig, FlowStep

    form = [{"name": "note", "required": False}, {"name": "next", "type": "buttons", "options": ["Adjust", "Done"]}]
    assert validate_answer(form, {"next": "Done"}) == {"note": "", "next": "Done"}
    with pytest.raises(ValueError, match="must be one of: Adjust, Done"):
        validate_answer(form, {"next": "Maybe"})
    with pytest.raises(ValueError, match="requires 'options'"):
        FormField(name="next", type="buttons")
    with pytest.raises(ValueError, match="more than one 'buttons' field"):
        FlowStep(id="review", type="hitl", message="Check", form=[form[1], {**form[1], "name": "other"}])
    with pytest.raises(ValueError, match="use 'choice' for the input"):
        FlowConfig(id="f", name="f", steps=[], inputs=[form[1]])


# --- run start -------------------------------------------------------------------------

FLOW_MD = """---
name: Brand research
inputs:
  - name: topics
    type: list
    description: One brand per line
  - name: depth
    type: number
    default: 2
    required: false
steps:
  - id: research
    type: loop
    over: "{{ inputs.topics }}"
    item_var: topic
    steps:
      - id: search
        type: agent
        agent_id: a
        task_id: t
        inputs:
          topic: "{{ topic }}"
          depth: "{{ inputs.depth }}"
---
"""


@pytest.fixture
def app(tmp_path, monkeypatch):
    project = make_project(tmp_path)
    (tmp_path / "flows").mkdir()
    (tmp_path / "flows" / "brands.md").write_text(FLOW_MD, encoding="utf-8")
    executor = FlowExecutorService()
    echo = EchoHandler()
    executor.register_custom_handler(StepType.AGENT, echo)
    manager = FlowRunManager(executor=executor)
    monkeypatch.setattr(flows_endpoint, "manager", manager)
    api = FastAPI()
    api.include_router(flows_endpoint.router, prefix="/flows")
    api.dependency_overrides[get_current_project] = lambda: project
    return api, manager, echo


def start(api, inputs):
    async def scenario():
        transport = httpx.ASGITransport(app=api)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            response = await client.post("/flows/brands/run", json={"inputs": inputs, "skip_checks": True})
            await asyncio.sleep(0.3)  # let the run finish
            return response

    return asyncio.run(scenario())


def test_run_gets_normalised_inputs(app):
    api, manager, echo = app
    response = start(api, {"topics": "tesa\nnivea"})
    assert response.status_code == 202, response.text
    # the loop ran over the list, depth came from the default, as a number
    assert [call[1] for call in echo.calls] == [
        {"topic": "tesa", "depth": 2},
        {"topic": "nivea", "depth": 2},
    ]


@pytest.mark.parametrize(
    "inputs, message",
    [({}, "'topics' is required"), ({"topics": "a", "depht": 3}, "Unknown field(s): depht")],
)
def test_invalid_inputs_start_nothing(app, inputs, message):
    api, manager, echo = app
    response = start(api, inputs)
    assert response.status_code == 422
    assert message in response.json()["detail"] and response.json()["detail"].startswith("Flow inputs:")
    assert echo.calls == []


# --- consistency check -----------------------------------------------------------------


def test_check_compares_steps_with_the_declared_inputs(project):  # noqa: F811
    declared = FLOW_OK.replace(
        "name: OK\n", "name: OK\ninputs:\n  - name: topic\n  - name: unused\n    required: false\n"
    )
    found = problems(project, declared)
    assert ("error", "search", "inputs.language",
            "Flow input 'language' is not declared (add it to the flow's inputs: topic, unused).") in found
    assert ("warning", None, "inputs.unused",
            "Flow input 'unused' is declared but no step uses it (reference it as {{ inputs.unused }}).") in found
    # flows without declarations keep working as before
    assert problems(project, FLOW_OK) == []


def test_duplicate_declarations_are_rejected():
    from visual_agent_forge.schemas.flows import FlowConfig

    with pytest.raises(ValueError, match="declared twice: topic"):
        FlowConfig(id="f", name="f", steps=[], inputs=[{"name": "topic"}, {"name": "topic"}])


# --- editor helpers ------------------------------------------------------------------------

from visual_agent_forge.frontend.components.flow_ui.flow_editor_model import undeclared_input_refs  # noqa: E402
from visual_agent_forge.frontend.components.frontmatter_document import FrontmatterDocument  # noqa: E402


def test_declare_from_steps_finds_undeclared_inputs_and_list_types():
    doc = FrontmatterDocument(FLOW_MD.replace("inputs:\n  - name: topics", "inputs:\n  - name: other", 1))
    assert undeclared_input_refs(doc.get(["steps"]), doc.get(["inputs"])) == [("topics", "list")]
    branchy = [{"id": "c", "type": "condition", "condition": "inputs.mode == 'x'",
                "then": [{"id": "a", "inputs": {"t": "{{ inputs.topic }}"}}]}]
    assert undeclared_input_refs(branchy, []) == [("mode", "text"), ("topic", "text")]


def test_new_inputs_key_goes_above_the_steps_and_keeps_comments():
    text = "---\nname: F  # keep me\nsteps:\n  - id: a\n    type: agent\n---\nBody\n"
    doc = FrontmatterDocument(text)
    doc.ensure_key_before(["inputs"], [], before="steps")
    doc.append(["inputs"], {"name": "topic", "type": "text"})
    assert doc.text == (
        "---\nname: F  # keep me\ninputs:\n  - name: topic\n    type: text\n"
        "steps:\n  - id: a\n    type: agent\n---\nBody\n"
    )
    doc.ensure_key_before(["inputs"], [], before="steps")  # existing key: unchanged
    assert doc.get(["inputs"]) == [{"name": "topic", "type": "text"}]
