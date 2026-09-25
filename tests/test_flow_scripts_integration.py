"""Integration test: real inline Python script steps through the run manager
(subprocess runner + persistence of script turns in the session history)."""

import asyncio

from flow_helpers import make_project
from visual_agent_forge.backend.core.database import get_session_by_path
from visual_agent_forge.backend.services.db_services import get_ui_session_history
from visual_agent_forge.backend.services.flows.flow_run_manager import FlowRunManager
from visual_agent_forge.schemas.flow_runs import FlowRunRequest

FLOW_MD = """---
name: Script Flow
steps:
  - id: topics
    type: script
    script: get_topics
    execution_mode: python
  - id: per_topic
    type: loop
    over: "{{ steps.topics }}"
    item_var: topic
    steps:
      - id: shout
        type: script
        script: shout
        inputs:
          word: "{{ topic }}"
---

```python
def get_topics():
    return ["a", "b"]

def shout(word):
    return word.upper() + "!"
```
"""


def test_inline_scripts_run_and_are_persisted(tmp_path):
    project = make_project(tmp_path)
    (tmp_path / "flows").mkdir()
    (tmp_path / "flows" / "scripts.md").write_text(FLOW_MD, encoding="utf-8")
    manager = FlowRunManager()

    async def scenario():
        run = await manager.start(project, "scripts", FlowRunRequest(session_id="s1"))
        while manager.is_active(run.execution_id):
            await asyncio.sleep(0.05)
        return run

    run = asyncio.run(scenario())
    assert run.status.value == "completed", run.error
    assert run.results["topics"] == ["a", "b"]
    assert run.results["per_topic"] == ["A!", "B!"]

    db = get_session_by_path(project.db_path)
    try:
        main = get_ui_session_history(db, session_id="s1", max_turns=None)
        iteration = get_ui_session_history(db, session_id="s1/per_topic_1", max_turns=None)
    finally:
        db.close()
    assert any("get_topics" in str(m) for m in main)
    assert any("B!" in str(m) for m in iteration)
