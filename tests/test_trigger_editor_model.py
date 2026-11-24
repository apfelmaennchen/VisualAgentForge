"""UI-free logic of the trigger cards in the flow editor, checked against the
shared FlowTrigger schema so the cards and the backend agree."""

import pytest

from visual_agent_forge.frontend.components.flow_ui import trigger_editor_model as model
from visual_agent_forge.frontend.components.flow_ui.flow_editor_model import validate_flow
from visual_agent_forge.frontend.components.frontmatter_document import FrontmatterDocument
from visual_agent_forge.schemas.flows import TRIGGER_KINDS, FlowConfig, FlowProblem

FLOW = """---
name: Demo
inputs:
  - name: topic
    type: text
steps:
  - id: first
    type: script
    script: run
---
"""


def config(triggers):
    return FlowConfig(id="demo", name="Demo", steps=[{"id": "a", "type": "script", "script": "run"}],
                      triggers=triggers)


@pytest.mark.parametrize("kind", [k for k in TRIGGER_KINDS if k != "watch"])
def test_a_new_trigger_of_every_kind_is_valid(kind):
    trigger = model.new_trigger(kind, ["other_flow"])
    assert model.kind_of(trigger) == kind
    assert config([trigger]).triggers[0].kind == kind


def test_a_new_watch_trigger_gets_a_read_only_tool():
    trigger = model.new_trigger("watch", read_only_tools=["imap_read_emails", "generic_api_request"])
    assert trigger["watch"]["tool"] == "generic_api_request" and config([trigger]).triggers[0].kind == "watch"
    assert model.new_trigger("watch", read_only_tools=["scrape_website"])["watch"]["tool"] == "scrape_website"
    with pytest.raises(ValueError, match="read-only tool"):  # none known: the card asks for one
        config([model.new_trigger("watch")])


def test_every_kind_has_fields_icon_and_label():
    for kind in TRIGGER_KINDS:
        assert model.FIELDS[kind] and kind in model.KIND_ICON and kind in model.KIND_LABEL
        # Every field is one of FlowTrigger's (or of its watch/webhook options)
        for spec in model.FIELDS[kind]:
            top = spec.key[0]
            assert top in FlowConfig.model_fields["triggers"].annotation.__args__[0].model_fields


def test_ids_as_the_backend_gives_them():
    triggers = [{"schedule": "0 7 * * *"}, {"every": "1h"}, {"schedule": "0 8 * * *"},
                {"id": "nightly", "schedule": "0 2 * * *"}, {"webhook": True}, {"webhook": {}}]
    assert model.effective_ids(triggers) == [t.id for t in config(triggers).triggers] == [
        "schedule", "every", "schedule_2", "nightly", "webhook", "webhook_2"]


@pytest.mark.parametrize("cron, text", [
    ("0 7 * * *", "every day at 07:00"),
    ("0 8 * * 1-5", "Mon–Fri at 08:00"),
    ("30 7 * * mon", "Mondays at 07:30"),
    ("0 7 * * 1,3,5", "Mon, Wed, Fri at 07:00"),
    ("0 7 * * 0", "Sundays at 07:00"),
    ("15 * * * *", "every hour at :15"),
    ("*/15 * * * *", "every 15 minutes"),
    ("0 6 1 * *", "on day 1 of every month at 06:00"),
    ("0 9,17 * * *", "every day at 09:00, 17:00"),
    ("0 7 1 1 *", "cron '0 7 1 1 *'"),
    ("0 7 * *", "cron '0 7 * *' (needs 5 fields)"),
])
def test_cron_in_words(cron, text):
    assert model.cron_text(cron) == text


def test_every_preset_reads_as_its_label():
    for label, expression in model.CRON_PRESETS:
        assert not model.cron_text(expression).startswith("cron"), label


@pytest.mark.parametrize("trigger, text", [
    ({"every": "15m"}, "every 15m from when it is switched on"),
    ({"folder": "scans", "pattern": ["*.pdf", "*.jpg"], "move": True},
     "every new *.pdf, *.jpg file in .forge/inbox/scans/ (moved into the run)"),
    ({"mail": "INBOX", "search": 'FROM "a@b.c"', "move_to": "Done"},
     'every new mail in INBOX matching FROM "a@b.c", then moved to Done'),
    ({"watch": {"tool": "generic_api_request", "when": "data.qty < 10"}},
     "calls generic_api_request every 15m; starts when data.qty < 10"),
    ({"watch": {"tool": "scrape_website", "every": "1h"}}, "calls scrape_website every 1h; starts when its result changes"),
    ({"webhook": True}, "when its URL is called (POST)"),
    ({"webhook": {"get": True, "signature_header": "X-Sig"}}, "when its URL is called (GET or POST), signed"),
    ({"after": "*", "status": ["failed", "cancelled"]}, "when a run of any other flow ends (failed or cancelled)"),
    ({"after": "write_invoice"}, "when a run of 'write_invoice' ends (completed)"),
    ({"knowledge": "contracts", "pattern": "*.pdf"}, "every new or changed *.pdf document in knowledge/contracts, once indexed"),
    ({"knowledge": "."}, "every new or changed document in the knowledge base, once indexed"),
    ({"inputs": {}}, "no kind set"),
])
def test_preview(trigger, text):
    assert model.preview(trigger) == text


def test_list_and_json_values():
    assert model.list_value("*.pdf") == "*.pdf"
    assert model.list_value(" *.pdf, *.jpg ,") == ["*.pdf", "*.jpg"]
    assert model.list_value("  ") is None
    assert model.list_text(["a", "b"]) == "a, b" and model.list_text(None) == ""
    assert model.json_value('{"id": 3}') == {"id": 3}
    assert model.json_value("plain text") == "plain text" and model.json_value("") is None
    assert model.json_text({"id": 3}) == '{\n  "id": 3\n}'
    assert model.body_references({"order": {"id": 1}, "bad key": 2})[:2] == [
        ('from the example: {"id": 1}', "{{ body.order }}"), ("from the example: 1", "{{ body.order.id }}")]


def test_problems_go_to_their_trigger_card():
    doc = FrontmatterDocument(FLOW)
    doc.ensure_key_before(["triggers"], [], before="steps")
    doc.append(["triggers"], {"schedule": "0 7 * *"})
    doc.append(["triggers"], {"every": "5s"})
    assert doc.text.index("triggers:") < doc.text.index("steps:")
    header = validate_flow(doc, "demo").header
    assert model.problems_for(0, "schedule", header, []) == [
        ("error", "schedule: '0 7 * *' needs 5 fields (minute hour day month weekday), e.g. '0 7 * * 1'.")]
    assert model.problems_for(1, "every", header, []) == [
        ("error", "every: '5s' is not an interval like '15m', '2h' or '1d'.")]
    assert all(model.is_trigger_problem(m) for m in header)

    server = [FlowProblem(severity="warning", message="w1", field="triggers.schedule.schedule"),
              FlowProblem(severity="error", message="e2", field="triggers.schedule_2.inputs"),
              FlowProblem(severity="error", message="flow", field="output")]
    assert model.problems_for(0, "schedule", [], server) == [("warning", "w1")]
    assert model.problems_for(1, "schedule_2", [], server) == [("error", "e2")]
    assert not model.is_trigger_problem("output") and model.is_trigger_problem("triggers.x.inputs")


def test_problems_of_trigger_1_are_not_those_of_trigger_10():
    local = ["triggers.10.every: bad", "triggers.1: kind missing"]
    assert model.problems_for(1, "every", local, []) == [("error", "kind missing")]
    assert model.problems_for(10, "x", local, []) == [("error", "every: bad")]


@pytest.mark.parametrize("type_words, raw, value", [
    ("list of text", "anna@example.com", ["anna@example.com"]),  # a list also for one value
    ("list of text", "a, b", ["a", "b"]),
    ("integer", "10", 10),
    ("number", "2.5", 2.5),
    ("integer", "ten", "ten"),  # left to the check
    ("text", "  offen ", "offen"),
    ("text", "", None),
])
def test_a_watch_argument_in_the_type_the_tool_takes(type_words, raw, value):
    assert model.arg_value(type_words, raw) == value
