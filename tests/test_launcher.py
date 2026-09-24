"""Launcher: listens where the UI expects the API, on IPv6, and in
development reloads on VAF's own code only."""

import subprocess

import pytest

from visual_agent_forge import launcher
from visual_agent_forge.config import PACKAGE_DIR, settings


def test_production_command(monkeypatch):
    monkeypatch.setattr(settings, "ENV", "production")
    monkeypatch.setattr(settings, "API_URL", "http://localhost:8000")
    cmd = launcher.uvicorn_command()
    assert cmd[cmd.index("--host") + 1] == "::"  # IPv6 stays
    assert cmd[cmd.index("--port") + 1] == "8000"
    assert "--reload" not in cmd


def test_port_follows_the_api_url(monkeypatch):
    monkeypatch.setattr(settings, "API_URL", "http://[::1]:8123/")
    assert launcher.api_port() == 8123
    monkeypatch.setattr(settings, "API_URL", "http://localhost")
    assert launcher.api_port() == 8000


def test_development_reloads_only_on_vaf_code(monkeypatch):
    monkeypatch.setattr(settings, "ENV", "development")
    cmd = launcher.uvicorn_command()
    assert "--reload" in cmd and cmd[cmd.index("--reload-dir") + 1] == str(PACKAGE_DIR)


def test_a_failing_server_exits_with_its_code(monkeypatch, capsys):
    monkeypatch.setattr(launcher.setup_check, "first_start", lambda interactive: None)
    monkeypatch.setattr(subprocess, "run", lambda cmd: subprocess.CompletedProcess(cmd, 1))
    with pytest.raises(SystemExit) as stop:
        launcher.main()
    assert stop.value.code == 1 and "exit code 1" in capsys.readouterr().err


def test_no_access_log(monkeypatch):
    # The UI polls every few seconds; a line per request buried VAF's own log lines
    assert "--no-access-log" in launcher.uvicorn_command()


def test_access_log_can_be_switched_on(monkeypatch):
    # VAF_ACCESS_LOG=true, e.g. to follow other apps using the API
    monkeypatch.setattr(settings, "ACCESS_LOG", True)
    assert "--no-access-log" not in launcher.uvicorn_command()
