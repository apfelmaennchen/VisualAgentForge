"""Doubled backslashes in a flow's scripts: a model writing Python as if
inside a JSON string (inkling-2-mini, 2026-11-27) made `"\\n".join(...)`
a backslash and an n and `r"\\d"` a backslash and a d; both run without an
error, so the check reports them."""

import pytest

from flow_helpers import make_project
from visual_agent_forge.backend.services.flows import script_escapes
from visual_agent_forge.backend.services.flows.flow_check_service import check_text

BS = "\\"  # one backslash, so the cases below read as the code a model wrote


@pytest.mark.parametrize("line, expected", [
    (f'return "{BS}{BS}n".join(lines)', f"line 2: '{BS}{BS}n' is a backslash and an n, not a line break"),
    (f'return f"## Fehler{BS}{BS}n{{lines}}"', f"line 2: '{BS}{BS}n' is a backslash and an n"),
    (f'return "a{BS}{BS}tb"', f"line 2: '{BS}{BS}t' is a backslash and an t, not a tab"),
    (f'return re.sub(r"^{BS}{BS}d+[.){BS}{BS}-:]", "", lines)',
     f"line 2: the raw string has '{BS}{BS}d', two backslashes: as a regex it matches a backslash followed by 'd'"),
])
def test_a_doubled_backslash_is_found(line, expected):
    found = script_escapes.problems(f"def f(lines):\n    {line}\n")
    assert len(found) == 1 and found[0].startswith(expected), found


@pytest.mark.parametrize("line", [
    f'return "{BS}n".join(lines)',  # a line break
    f'return lines.replace("{BS}{BS}n", "{BS}n")',  # unescaping a text with backslash-n in it
    f'return "{BS}{BS}n" in lines',
    f'return lines.split("{BS}{BS}t")',
    f'return re.sub("{BS}{BS}d+", "", lines)',  # an ordinary string to re: the regex \d
    f'return re.sub(r"^{BS}d+{BS}s*", "", lines)',
    'return chr(92) + "n"',
])
def test_what_is_meant_is_left_alone(line):
    assert script_escapes.problems(f"def f(lines):\n    {line}\n") == []


def test_the_check_reports_it_once_per_code_block(tmp_path):
    """An error (a correction round fixes it), at the first step that runs
    the block, not again for the second function of the same block."""
    text = ("---\nname: F\nsteps:\n"
            "  - id: a\n    type: script\n    script: table\n    execution_mode: python\n"
            "  - id: b\n    type: script\n    script: other\n    execution_mode: python\n"
            "---\n```python\ndef table():\n"
            f'    return "{BS}{BS}n".join(["a", "b"])\n\ndef other():\n    return 1\n```\n')
    problems = check_text(text, make_project(tmp_path), "f")
    assert [(p.severity, p.step_id) for p in problems] == [("error", "a")]
    assert problems[0].message.startswith(f"Script 'table', line 2: '{BS}{BS}n' is a backslash and an n")
