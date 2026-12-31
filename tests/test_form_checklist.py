"""A review's checklist field: one row per item to tick instead of a table
above and a list of URLs below to match against it (Collect sources,
2026-12-30)."""
import asyncio

import pytest

from flow_helpers import make_project
from visual_agent_forge.backend.services.flows.flow_check_service import check_flow
from visual_agent_forge.backend.services.flows.flow_executor_service import FlowExecutorService
from visual_agent_forge.backend.services.flows.flow_loader_service import FlowLoaderService
from visual_agent_forge.schemas.flow_runs import FlowRunState, FlowRunStatus
from visual_agent_forge.schemas.forms import FormField, checklist_items, validate_form_values

ITEMS = [{"value": "https://a.org", "label": "**[A](https://a.org)** · useful"},
         {"value": "https://b.org", "label": "**[B](https://b.org)**"}]

FLOW = """---
name: Pick
steps:
  - id: rows
    type: script
    script: rows
  - id: review
    type: hitl
    message: Pick the sources.
    form:
      - name: keep
        type: checklist
        items: "{{ steps.rows }}"
        default: "{{ steps.rows | map(attribute='value') | list | first }}"
  - id: picked
    type: script
    script: count
    inputs:
      keep: "{{ steps.review.keep }}"
---
```python
def rows():
    return [{"value": "https://a.org", "label": "A"}, {"value": "https://b.org", "label": "B"}]

def count(keep):
    return len(keep)
```
"""


def keep_field(**extra):
    return FormField(name="keep", type="checklist", items=ITEMS, **extra)


def test_the_answer_is_the_ticked_values():
    assert validate_form_values([keep_field()], {"keep": ["https://b.org"]}) == {"keep": ["https://b.org"]}


def test_a_value_that_is_not_an_item_is_refused():
    with pytest.raises(ValueError, match="not among its items: https://evil.org"):
        validate_form_values([keep_field()], {"keep": ["https://a.org", "https://evil.org"]})


def test_nothing_ticked():
    assert validate_form_values([keep_field(required=False)], {"keep": []}) == {"keep": []}
    with pytest.raises(ValueError, match="'keep' is required"):
        validate_form_values([keep_field()], {"keep": []})


def test_a_checklist_needs_items():
    with pytest.raises(ValueError, match="requires 'items'"):
        FormField(name="keep", type="checklist")


def test_items_are_texts_or_value_and_label():
    assert checklist_items(["x", {"value": "y", "label": "**Y**"}, {"value": "z"}, {"label": "no value"}]) == [
        ("x", "x"), ("y", "**Y**"), ("z", "z")]
    assert checklist_items("{{ steps.rows }}") == []  # a template not rendered yet


def test_the_review_gets_its_items_from_the_run(tmp_path):
    project = make_project(tmp_path)
    flow = FlowLoaderService().load_flow_from_text(FLOW, "pick")
    run = FlowRunState(execution_id="r", flow_id="pick", session_id="s", inputs={})
    executor = FlowExecutorService()
    asyncio.run(executor.execute(run, flow, project))
    assert run.status is FlowRunStatus.AWAITING_INPUT, run.error
    keep = run.steps["review"].request["form"][0]
    assert keep["items"] == [{"value": "https://a.org", "label": "A"}, {"value": "https://b.org", "label": "B"}]
    assert keep["default"] == "https://a.org"


def test_the_check_reads_the_items_template(tmp_path):
    project = make_project(tmp_path)
    flow = FlowLoaderService().load_flow_from_text(FLOW.replace('items: "{{ steps.rows }}"',
                                                                'items: "{{ steps.nope }}"'), "pick")
    problems = [(p.severity, p.field) for p in check_flow(flow, project)]
    assert ("error", "form.keep.items") in problems
