"""
Visual Agent Forge - Server
===========================
Runs the app with uvicorn on every address of VAF_HOST (the launcher starts
this module as a process of its own). uvicorn's command line takes one
--host, but 'localhost' means two sockets: 127.0.0.1 and ::1, so a browser
reaches VAF whichever of the two `localhost` resolves to.
"""

from __future__ import annotations

import errno
import ipaddress
import socket
import sys

import uvicorn
from uvicorn.supervisors import ChangeReload

from visual_agent_forge.config import PACKAGE_DIR, settings

APP = "visual_agent_forge.frontend.main:app"
LOCALHOST = ("127.0.0.1", "::1")


def listen_addresses(host: str) -> list[str]:
    """'localhost' -> both loopback addresses; others as given, e.g. '::'."""
    addresses: list[str] = []
    for name in (part.strip().strip("[]") for part in (host or "localhost").split(",")):
        for address in LOCALHOST if name in ("", "localhost") else (name,):
            if address not in addresses:
                addresses.append(address)
    return addresses


def is_local_only(addresses: list[str]) -> bool:
    try:
        return all(ipaddress.ip_address(a).is_loopback for a in addresses)
    except ValueError:  # a host name
        return False


# A family the system does not have (IPv6 switched off): errno, and Windows' own codes
_NO_FAMILY = {errno.EAFNOSUPPORT, errno.EADDRNOTAVAIL, 10047, 10049}


def bind(address: str, port: int) -> socket.socket:
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        # Windows: SO_REUSEADDR would let a second VAF take the same port;
        # this makes the port ours alone
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:
        # POSIX: restart right after a stop (the old connections' TIME_WAIT);
        # a port in use by a running server still fails
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if family == socket.AF_INET6 and hasattr(socket, "IPV6_V6ONLY"):
        # '::' also takes IPv4 where the system allows it (as before); an IPv6
        # address next to an IPv4 one must not also claim the IPv4 port
        sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0 if address == "::" else 1)
    try:
        sock.bind((address, port))
    except OSError:
        sock.close()
        raise
    sock.set_inheritable(True)
    return sock


def bind_all(addresses: list[str], port: int) -> list[socket.socket]:
    """A socket per address. Of 'localhost', one family may be missing
    (a system without IPv6); an address named explicitly must work."""
    sockets = []
    for address in addresses:
        try:
            sockets.append(bind(address, port))
        except OSError as err:
            if address in LOCALHOST and set(addresses) >= set(LOCALHOST) and err.errno in _NO_FAMILY:
                print(f"Not listening on {address}: {err}", file=sys.stderr)
                continue
            for sock in sockets:
                sock.close()
            hint = ""
            if err.errno in (errno.EADDRINUSE, 10048):
                hint = (f"\nPort {port} is in use: is Visual Agent Forge already running? Another port: "
                        f"VAF_API_URL=http://localhost:{port + 1} in ~/VisualAgentForge/.env.")
            raise SystemExit(f"Cannot listen on {address} port {port}: {err}{hint}") from None
    if not sockets:
        raise SystemExit(f"Cannot listen on any address of '{settings.HOST}' port {port}.")
    return sockets


def _url(sock: socket.socket) -> str:
    host, port = sock.getsockname()[:2]
    return f"http://[{host}]:{port}" if ":" in host else f"http://{host}:{port}"


def run(port: int) -> None:
    development = settings.ENV == "development"
    config = uvicorn.Config(
        APP,
        port=port,
        # No line per HTTP request unless asked for: the UI polls every few seconds
        access_log=settings.ACCESS_LOG,
        # Only VAF's own code: started from the home folder, a script saved in
        # a project restarted the server mid-session
        reload=development,
        reload_dirs=[str(PACKAGE_DIR)] if development else None,
    )
    sockets = bind_all(listen_addresses(settings.HOST), port)
    print(f"Visual Agent Forge: http://localhost:{port}  (listening on "
          + ", ".join(_url(s) for s in sockets) + ")", flush=True)
    server = uvicorn.Server(config)
    if development:
        ChangeReload(config, target=server.run, sockets=sockets).run()
    else:
        server.run(sockets=sockets)


if __name__ == "__main__":
    run(int(sys.argv[1]))
