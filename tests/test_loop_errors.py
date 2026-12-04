"""A loop with on_error: continue whose results a script pairs with the list
it goes over: a failed item shifts every result after it (qwen4's
*sources*, 2026-12-04). The check reports it; collect keeps the place."""

import pytest

from flow_helpers import make_project
from visual_agent_forge.backend.services.flows.flow_draft import check_text

FLOW = """---
name: F
inputs:
  - name: pages
    type: list
steps:
  - id: prepare
    type: script
    script: prepare
    execution_mode: python
    inputs:
      pages: "{{{{ inputs.pages }}}}"
  - id: rate
    type: loop
    over: "{{{{ steps.prepare.items }}}}"
    item_var: page
    on_error: {on_error}
    steps:
      - id: one
        type: script
        script: one
        execution_mode: python
        inputs:
          page: "{{{{ page }}}}"
  - id: join
    type: script
    script: join
    execution_mode: python
    inputs:
      ratings: "{{{{ steps.rate }}}}"
      {second}
---
```python
def prepare(pages):
    return {{"items": pages}}

def one(page):
    return page

def join(ratings, items=None):
    return ratings
```
"""


def problems(tmp_path, on_error, second='items: "{{ steps.prepare.items }}"'):
    text = FLOW.format(on_error=on_error, second=second)
    return [p for p in check_text(text, make_project(tmp_path), "f") if p.field == "on_error"]


def test_continue_before_a_pairing_is_an_error(tmp_path):
    found = problems(tmp_path, "continue")
    assert [(p.severity, p.step_id) for p in found] == [("error", "rate")]
    assert found[0].message.startswith("Loop 'rate' leaves failed items out (on_error: continue), and script "
                                       "step 'join' gets its results together with steps.prepare.items")
    assert "Use on_error: collect" in found[0].message


@pytest.mark.parametrize("on_error, second", [
    ("collect", 'items: "{{ steps.prepare.items }}"'),  # the place is kept
    ("fail", 'items: "{{ steps.prepare.items }}"'),
    ("continue", ""),  # the results on their own: nothing to pair with
])
def test_what_keeps_the_pairing_is_no_error(tmp_path, on_error, second):
    assert problems(tmp_path, on_error, second) == []
