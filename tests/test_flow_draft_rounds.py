"""Two mistakes of the check that cost mistral-5-nano its build of the
minutes flow (vaf bench-build, 2026-12-20): a script returning
{"text": ...} taken for text, and a correction that sent its flow
without the task and agent files of the round before."""

import pytest

from flow_helpers import make_project
from tool_helpers import run_tool
from visual_agent_forge.backend.forge.tools.library.flow_tools import check_flow_draft
from visual_agent_forge.backend.services.flows import result_shapes
from visual_agent_forge.backend.services.flows.flow_draft import check_text


@pytest.fixture
def project(tmp_path):
    project = make_project(tmp_path)
    project.ensure_directories()
    (project.agents_dir / "zeugnis_pruefer.md").write_text("---\nname: zeugnis_pruefer\nmodel: m\n---\nHi\n")
    return project


def test_a_script_returning_a_text_field_is_not_text(project):
    code = 'def format_review(merged):\n    lines = []\n    return {"text": "\\n".join(lines)}\n'
    assert result_shapes.script_shape(code, "format_review") == {"text": None}
    assert result_shapes.script_shape("def f():\n    return 'a'\n", "f") == result_shapes.TEXT_SHAPE
    flow = ("---\nname: f\nsteps:\n  - id: format_review\n    type: script\n    execution_mode: python\n"
            "    script: format_review\n    inputs:\n      merged: x\n  - id: review\n    type: hitl\n"
            "    message: Check\n    form:\n      - name: tasks\n        type: textarea\n"
            "        default: \"{{ steps.format_review.text }}\"\n---\n```python\n" + code + "```\n")
    messages = [p.message for p in check_text(flow, project)]
    assert not any("format_review.text" in m for m in messages), messages


def _file(text):
    return f"````markdown\n{text}````\n"


def test_a_correction_with_its_flow_keeps_the_files_it_still_uses(project):
    flow = ("---\nname: minutes\nsteps:\n  - id: a\n    type: agent\n    agent_id: extractor\n"
            "    task_id: extract\n    inputs:\n      text: x\n---\n")
    agent = "---\nname: extractor\nmodel: default\n---\nYou extract.\n"
    task = "---\nname: extract\ninput_variables: [text]\n---\nTasks in {{ text }}.\n"
    unused = "---\nname: old_merge\ninput_variables: [tasks]\n---\nMerge {{ tasks }}.\n"
    round_before = "Draft.\n\n" + _file(flow) + "\n" + _file(agent) + "\n" + _file(task) + "\n" + _file(unused)
    answer = "Only the flow changed.\n\n" + _file(flow.replace("text: x", "text: y"))
    data = run_tool(check_flow_draft, project, json_output=True, flow_text=answer,
                    previous_answer=round_before).data
    assert data["errors"] == 0, data["report"]
    assert [t.strip() for t in data["task_files"]] == [task.strip()]  # not old_merge: no step names it
    assert [a.strip() for a in data["agent_files"]] == [agent.strip()]
    assert "not the file(s) 'extract', 'extractor' it uses" in data["report"]
    assert "You extract." in data["answer"]  # handed on to the next round and Take over all
    # A file sent again is the answer's, not the round before's
    again = answer + "\n" + _file(task.replace("Tasks in", "All tasks in"))
    data = run_tool(check_flow_draft, project, json_output=True, flow_text=again,
                    previous_answer=round_before).data
    assert [t.strip() for t in data["task_files"]] == [task.replace("Tasks in", "All tasks in").strip()]
    assert "'extractor' it uses" in data["report"]
