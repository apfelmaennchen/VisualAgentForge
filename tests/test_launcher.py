"""Launcher and server: listens where the UI expects the API, on localhost
(IPv4 and IPv6) unless VAF_HOST says otherwise, warns when VAF is
reachable from the network."""

import errno
import socket
import subprocess
import sys

import pytest

from visual_agent_forge import launcher, server
from visual_agent_forge.config import settings


def test_server_command_uses_the_api_port(monkeypatch):
    monkeypatch.setattr(settings, "API_URL", "http://localhost:8123")
    assert launcher.server_command() == [sys.executable, "-m", "visual_agent_forge.server", "8123"]


def test_port_follows_the_api_url(monkeypatch):
    monkeypatch.setattr(settings, "API_URL", "http://[::1]:8123/")
    assert launcher.api_port() == 8123
    monkeypatch.setattr(settings, "API_URL", "http://localhost")
    assert launcher.api_port() == 8000


@pytest.mark.parametrize(
    "host, addresses, local",
    [
        ("localhost", ["127.0.0.1", "::1"], True),  # the default: IPv4 and IPv6, this computer only
        ("", ["127.0.0.1", "::1"], True),
        ("::1", ["::1"], True),
        ("::", ["::"], False),
        ("0.0.0.0", ["0.0.0.0"], False),
        ("localhost, 192.168.1.20", ["127.0.0.1", "::1", "192.168.1.20"], False),
        ("[::1],127.0.0.1", ["::1", "127.0.0.1"], True),
        ("nas.local", ["nas.local"], False),
    ],
)
def test_listen_addresses(host, addresses, local):
    assert server.listen_addresses(host) == addresses
    assert server.is_local_only(addresses) is local


def test_warning_only_when_reachable_from_the_network(monkeypatch):
    assert settings.HOST == "localhost"
    assert launcher.exposure_warning() is None
    monkeypatch.setattr(settings, "HOST", "0.0.0.0")
    assert "reachable from the network" in launcher.exposure_warning()


def test_localhost_without_ipv6_still_listens_on_ipv4(monkeypatch, capsys):
    real_bind = server.bind

    def bind(address, port):
        if address == "::1":
            raise OSError(errno.EAFNOSUPPORT, "Address family not supported by protocol")
        return real_bind(address, port)

    monkeypatch.setattr(server, "bind", bind)
    sockets = server.bind_all(["127.0.0.1", "::1"], 0)
    try:
        assert [s.family for s in sockets] == [socket.AF_INET]
        assert "Not listening on ::1" in capsys.readouterr().err
    finally:
        for sock in sockets:
            sock.close()


def test_an_address_named_explicitly_must_work(monkeypatch):
    def bind(address, port):
        raise OSError(99, "Cannot assign requested address")

    monkeypatch.setattr(server, "bind", bind)
    with pytest.raises(SystemExit, match="Cannot listen on 10.9.9.9"):
        server.bind_all(["10.9.9.9"], 8000)


def test_a_failing_server_exits_with_its_code(monkeypatch, capsys):
    monkeypatch.setattr(launcher.setup_check, "first_start", lambda interactive: None)
    monkeypatch.setattr(subprocess, "run", lambda cmd: subprocess.CompletedProcess(cmd, 1))
    with pytest.raises(SystemExit) as stop:
        launcher.main()
    assert stop.value.code == 1 and "exit code 1" in capsys.readouterr().err
