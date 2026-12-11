"""vaf CLI: projects, inputs, lock, approvals without UI, flow run exit codes."""

import json
import os

import pytest

from visual_agent_forge import cli
from visual_agent_forge.config import settings

SCRIPT_FLOW = '''---
name: Greeting
inputs:
  - name: who
    type: text
  - name: times
    type: number
    default: 2
    required: false
steps:
  - id: greet
    type: script
    script: greet
    inputs:
      who: "{{ inputs.who }}"
      times: "{{ inputs.times }}"
---

```python #greet
def greet(who, times):
    return " ".join(["hello " + who] * times)
```
'''

REVIEW_FLOW = '''---
name: Needs a person
steps:
  - id: ask
    type: hitl
    message: "Please confirm."
    form:
      - name: ok
        type: bool
---
'''


@pytest.fixture
def vaf_home(tmp_path, monkeypatch):
    """A data folder with one registered project 'demo'."""
    monkeypatch.setattr(settings, "DIR", tmp_path)
    project = tmp_path / "projects" / "demo"
    (project / "flows").mkdir(parents=True)
    (project / "flows" / "greeting.md").write_text(SCRIPT_FLOW, encoding="utf-8")
    (project / "flows" / "review.md").write_text(REVIEW_FLOW, encoding="utf-8")
    (tmp_path / "projects.json").write_text(json.dumps({"projects": {"p1": {
        "id": "p1", "name": "Demo", "slug": "demo", "path": str(project), "api_key_hash": "x",
    }}}), encoding="utf-8")
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)  # unattended, like cron
    # Commands that run flows install a decider; restored after each test
    from visual_agent_forge.backend.services.approval_service import approval_registry
    monkeypatch.setattr(approval_registry, "decider", None)
    return project


def test_parse_inputs(tmp_path):
    file = tmp_path / "in.json"
    file.write_text('{"who": "file", "tags": ["a"]}')
    assert cli.parse_inputs(["who=Anna", 'list=["x", "y"]', "eq=a=b"], str(file)) == {
        "who": "Anna", "tags": ["a"], "list": ["x", "y"], "eq": "a=b",
    }
    with pytest.raises(cli.CliError, match="key=value"):
        cli.parse_inputs(["nokey"], None)


def test_project_resolution(vaf_home):
    assert cli.resolve_project(None).slug == "demo"  # the only project
    assert cli.resolve_project("p1").slug == "demo"
    with pytest.raises(cli.CliError, match="Unknown project 'x'. Projects: demo"):
        cli.resolve_project("x")


def test_run_completes_with_declared_inputs(vaf_home, capsys):
    assert cli.main(["flow", "run", "greeting", "--input", "who=Anna"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "completed       greet" in out and "hello Anna hello Anna" in out  # default times=2


def test_json_output_is_clean(vaf_home, capsys):
    assert cli.main(["flow", "run", "greeting", "-i", "who=Bo", "-i", "times=1", "--json"]) == 0
    state = json.loads(capsys.readouterr().out)
    assert state["status"] == "completed" and state["results"]["greet"] == "hello Bo"
    assert state["inputs"] == {"who": "Bo", "times": 1}


def test_invalid_inputs_and_unknown_flow_do_not_start(vaf_home, capsys):
    assert cli.main(["flow", "run", "greeting"]) == cli.EXIT_NOT_STARTED
    assert "'who' is required" in capsys.readouterr().err
    assert cli.main(["flow", "run", "nope"]) == cli.EXIT_NOT_STARTED
    assert cli.main(["flow", "run", "greeting", "--project", "other"]) == cli.EXIT_NOT_STARTED


def test_waiting_for_input_exits_with_3(vaf_home, capsys):
    assert cli.main(["flow", "run", "review"]) == cli.EXIT_WAITING
    assert "open it in the UI" in capsys.readouterr().out
    cli.main(["flow", "runs", "review"])
    assert "awaiting_input" in capsys.readouterr().out


def test_lock_prevents_overlapping_runs(vaf_home):
    project = cli.resolve_project("demo")
    with cli.run_lock(project, "greeting", "nightly"):
        with pytest.raises(cli.LockedError, match="already running"):
            with cli.run_lock(project, "greeting", "nightly"):
                pass
        with cli.run_lock(project, "greeting", "other-session"):
            pass  # other sessions are independent
    # a stale lock of a crashed run is taken over
    lock = vaf_home / ".forge" / "locks" / "greeting__nightly.lock"
    lock.write_text("999999999")
    with cli.run_lock(project, "greeting", "nightly"):
        assert lock.read_text() == str(os.getpid())
    assert not lock.exists()


def test_unattended_approvals_are_rejected_at_once():
    from visual_agent_forge.backend.services.approval_service import approval_registry

    try:
        cli.install_approval_decider(interactive=False)
        decision = approval_registry.decider("smtp_send_email", {"to_addresses": ["a@b.c"]})
        assert not decision.approved and decision.status == "rejected"
        assert "auto_approve" in decision.comment
    finally:
        approval_registry.decider = None


def test_check_and_list(vaf_home, capsys):
    assert cli.main(["flow", "check", "greeting"]) == 0
    assert cli.main(["flow", "list"]) == 0
    out = capsys.readouterr().out
    assert "greeting" in out and "who:text" in out and "times?:number" in out


def test_tool_calls_log(vaf_home, capsys):
    from datetime import datetime, timezone

    from visual_agent_forge.backend.core.database import get_session_by_path
    from visual_agent_forge.backend.services.tool_call_log import write_tool_call

    project = cli.resolve_project("demo")
    with get_session_by_path(project.db_path) as db:
        for n, (error, approval) in enumerate([(False, None), (True, "rejected")]):
            write_tool_call(db, {
                "started_at": datetime(2026, 9, 24, 10, n, tzinfo=timezone.utc), "tool": "imap_delete_email",
                "args": {"email_ids": [str(n)]}, "session_id": "inbox", "job_id": f"j{n}", "agent_id": "mailer",
                "approval": approval, "executed": not error, "is_error": error, "result": "x" * 5000,
            })
    assert cli.main(["tool-calls"]) == cli.EXIT_OK
    lines = capsys.readouterr().out.splitlines()
    assert "✔ imap_delete_email" in lines[0] and "✘ imap_delete_email [rejected]" in lines[1]
    assert lines[2].startswith("    → xxx")  # results of failed calls
    assert cli.main(["tool-calls", "--job", "j0", "--json"]) == cli.EXIT_OK
    [row] = json.loads(capsys.readouterr().out)
    assert row["args"] == {"email_ids": ["0"]} and row["result"].endswith("[1000 more characters]")


def test_knowledge_reindex(vaf_home, capsys, monkeypatch):
    # The knowledge review turned KnowledgeService into functions and left
    # this command calling a method that no longer existed
    from visual_agent_forge.backend.services.knowledge import embeddings

    monkeypatch.setattr(embeddings, "embed", lambda texts, model=None, stats=None: [[1.0] * 2560 for _ in texts])
    knowledge = vaf_home / "knowledge"  # vaf_home is the project folder
    knowledge.mkdir(parents=True, exist_ok=True)
    (knowledge / "terms.md").write_text("# Terms\n\nPayment within 30 days.\n", encoding="utf-8")
    assert cli.main(["knowledge", "reindex"]) == cli.EXIT_OK
    assert "knowledge/: 1 indexed, 0 unchanged, 0 removed, 0 failed" in capsys.readouterr().out


def test_triggers_list_switch_and_fire(vaf_home, capsys):
    """A test fire runs the flow with the trigger's inputs and session."""
    scheduled = SCRIPT_FLOW.replace("steps:\n", "triggers:\n  - id: weekly\n    schedule: '0 7 * * 1'\n"
                                    "    session: weekly-anna\n    inputs: {who: Anna, times: 1}\nsteps:\n", 1)
    (vaf_home / "flows" / "weekly.md").write_text(scheduled, encoding="utf-8")

    assert cli.main(["triggers", "list"]) == cli.EXIT_OK
    assert "off  weekly" in capsys.readouterr().out
    assert cli.main(["triggers", "on", "weekly"]) == cli.EXIT_OK  # the flow's only trigger
    assert "is on, next" in capsys.readouterr().out
    assert cli.main(["triggers", "list", "weekly"]) == cli.EXIT_OK
    listed = capsys.readouterr().out
    assert listed.startswith("on   weekly") and "schedule 0 7 * * 1" in listed

    assert cli.main(["triggers", "fire", "weekly", "--json"]) == cli.EXIT_OK
    state = json.loads(capsys.readouterr().out)
    assert state["results"]["greet"] == "hello Anna" and state["session_id"] == "weekly-anna"
    assert cli.main(["triggers", "list"]) == cli.EXIT_OK
    assert "last: started" in capsys.readouterr().out

    assert cli.main(["triggers", "off", "weekly", "nope"]) == cli.EXIT_NOT_STARTED
    assert cli.main(["triggers", "fire", "greeting"]) == cli.EXIT_NOT_STARTED  # no triggers


def test_flow_record_writes_the_run_record(vaf_home, capsys):
    """A run waiting for its review already has a record on request: what
    happened so far, the question it waits on."""
    assert cli.main(["flow", "run", "review"]) == cli.EXIT_WAITING
    capsys.readouterr()
    cli.main(["flow", "runs", "review"])
    run_id = capsys.readouterr().out.split()[-1]
    assert cli.main(["flow", "record", run_id]) == cli.EXIT_OK
    out = capsys.readouterr().out.strip()
    assert out.startswith("Run record: ") and out.endswith(f"run_record_{run_id[:8]}.md")
    assert cli.main(["flow", "record", run_id, "--print"]) == cli.EXIT_OK
    printed = capsys.readouterr().out
    assert printed.startswith("# Run record: Needs a person") and "Please confirm." in printed
    assert cli.main(["flow", "record", "nope"]) == cli.EXIT_NOT_STARTED


def test_version_is_shown(capsys):
    from visual_agent_forge import APP_VERSION

    with pytest.raises(SystemExit) as done:
        cli.build_parser().parse_args(["--version"])
    assert done.value.code == 0
    assert capsys.readouterr().out.strip() == f"vaf {APP_VERSION}"
