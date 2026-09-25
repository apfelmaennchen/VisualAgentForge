"""Project .env: changes are picked up while the server runs; clear errors."""

import os
import time

from flow_helpers import make_project
from tool_helpers import run_tool
from visual_agent_forge.backend.core.project_loader import build_project_context
from visual_agent_forge.backend.forge.tools.library import smtp_tool
from visual_agent_forge.backend.forge.tools.library.smtp_tool import smtp_send_email


def write_env(path, text):
    path.write_text(text, encoding="utf-8")
    # make sure the modification time changes even on coarse file systems
    stamp = time.time() + 1 + len(text) / 1000
    os.utime(path, (stamp, stamp))


def test_env_added_while_running_is_seen(tmp_path):
    write_env(tmp_path / ".env", "IMAP_SERVER=imap.x\nIMAP_USER=me\n")
    project = build_project_context("p", "P", "p", str(tmp_path))
    assert project.get_env("IMAP_USER") == "me"
    assert project.get_env("SMTP_USER") is None

    write_env(tmp_path / ".env", "IMAP_SERVER=imap.x\nIMAP_USER=me\nSMTP_USER=me@x.de\n")
    assert project.get_env("SMTP_USER") == "me@x.de"


def test_missing_smtp_settings_name_the_file_and_what_was_found(tmp_path, monkeypatch):
    for key in [k for k in os.environ if k.startswith("SMTP_")]:
        monkeypatch.delenv(key)
    project = make_project(tmp_path)
    write_env(tmp_path / ".env", "SMTP_SERVER=smtp.x\nSMTP_USERNAME=me@x.de\nSMTP_PASSWORD=secret\n")
    monkeypatch.setattr(smtp_tool.smtplib, "SMTP", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no connect")))
    result = run_tool(smtp_send_email, project, to_addresses=["a@x.de"], subject="s", body="b")
    assert result.is_error
    assert "SMTP_SENDER_EMAIL or SMTP_USER missing in" in result and str(tmp_path / ".env") in result
    assert "SMTP_SERVER, SMTP_USERNAME" in result  # the likely typo is visible
    assert "secret" not in result  # names only, never values
