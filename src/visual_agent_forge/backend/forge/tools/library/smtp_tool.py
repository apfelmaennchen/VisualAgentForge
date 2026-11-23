"""
Visual Agent Forge - SMTP Email Tool
====================================
Sends plain-text or HTML emails, optionally with attachments from the
session folders or the knowledge folder.

- Attachments are resolved with the tool path rules: files outside the
  workbench/knowledge folder (e.g. ~/.ssh, the project's .env) can never be
  attached.
- Messages are built with email.message.EmailMessage (default policy):
  line breaks in headers are rejected instead of injecting headers.
- Credentials come from the project configuration: SMTP_SERVER, SMTP_USER,
  SMTP_PASSWORD, optional SMTP_PORT (587), SMTP_USE_TLS (true),
  SMTP_USE_SSL (false) and SMTP_SENDER_EMAIL (default: SMTP_USER).

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import mimetypes
import re
import smtplib
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid, parseaddr
from typing import Annotated

from pydantic import Field

from visual_agent_forge.backend.forge.tools.path_resolver import resolve_input_path
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.schemas.tools import ToolCategory
from visual_agent_forge.backend.schemas.project import ProjectContext

MAX_ATTACHMENTS_MB = 20  # all attachments together
MAX_RECIPIENTS = 20
TIMEOUT_SECONDS = 30

_ADDRESS = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")


def _truthy(value: str | None, default: bool) -> bool:
    return default if value is None else value.strip().lower() in ("true", "1", "yes")


def smtp_connection(project: ProjectContext) -> smtplib.SMTP:
    """Connected and authenticated SMTP client (use as context manager)."""
    host = project.get_env("SMTP_SERVER")
    username = project.get_env("SMTP_USER")
    password = project.get_env("SMTP_PASSWORD")
    missing = [n for n, v in (("SMTP_SERVER", host), ("SMTP_USER", username), ("SMTP_PASSWORD", password)) if not v]
    if missing:
        raise ValueError(project.missing_env_message("SMTP", missing, "SMTP_"))
    try:
        port = int(project.get_env("SMTP_PORT") or 587)
    except ValueError:
        port = 587

    if _truthy(project.get_env("SMTP_USE_SSL"), False) or port == 465:
        smtp: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=TIMEOUT_SECONDS)
    else:
        smtp = smtplib.SMTP(host, port, timeout=TIMEOUT_SECONDS)
        if _truthy(project.get_env("SMTP_USE_TLS"), True):
            smtp.starttls()
    try:
        smtp.login(username, password)
    except Exception:
        smtp.close()
        raise
    return smtp


def check_addresses(addresses: list[str] | None, label: str) -> list[str]:
    """Plain, valid addresses ("Anna <anna@x.de>" is accepted as anna@x.de)."""
    result = []
    for raw in addresses or []:
        if re.search(r"[\r\n]", str(raw)):
            raise ValueError(f"Invalid {label} address {raw!r}.")
        _, address = parseaddr(str(raw))
        if not _ADDRESS.match(address):
            raise ValueError(f"Invalid {label} address {raw!r}.")
        result.append(address)
    return result


@ollama_tool(
    category=ToolCategory.MAIL,
    name="smtp_send_email",
    data_note='text: a confirmation (to whom, which subject)',
    description=(
        "Sends an email to one or more recipients, as plain text or HTML, optionally with "
        "attachments (file names from the session's work folder or the knowledge folder). "
        "A person approves every email before it is sent."
    ),
    requires_approval=True,
    # A flow that always writes to the same address (your own) may send unattended
    safe_when_fixed=("to_addresses", "cc_addresses"),
)
def smtp_send_email(
    _project: ProjectContext,
    _session_id: str,
    to_addresses: Annotated[list[str], Field(description="Recipients, e.g. ['anna@example.com']")],
    subject: Annotated[str, Field(description="Subject line")],
    body: Annotated[str, Field(description="Message text")],
    is_html: Annotated[bool, Field(default=False, description="True if the body is HTML")] = False,
    attachments: Annotated[
        list[str] | None,
        Field(default=None, description="File names or paths to attach, e.g. ['offer.pdf']"),
    ] = None,
    cc_addresses: Annotated[
        list[str] | None, Field(default=None, description="CC recipients")
    ] = None,
) -> str:
    to = check_addresses(to_addresses, "recipient")
    cc = check_addresses(cc_addresses, "CC")
    if not to:
        raise ValueError("At least one recipient is required.")
    if len(to) + len(cc) > MAX_RECIPIENTS:
        raise ValueError(f"At most {MAX_RECIPIENTS} recipients per email.")
    if re.search(r"[\r\n]", subject or ""):
        raise ValueError("The subject must be a single line.")

    sender = _project.get_env("SMTP_SENDER_EMAIL") or _project.get_env("SMTP_USER")
    if not sender:
        raise ValueError(_project.missing_env_message("The sender address", ["SMTP_SENDER_EMAIL or SMTP_USER"], "SMTP_"))
    sender_name, sender_address = parseaddr(sender)

    message = EmailMessage()
    message["From"] = formataddr((sender_name, sender_address)) if sender_name else sender_address
    message["To"] = ", ".join(to)
    if cc:
        message["Cc"] = ", ".join(cc)
    message["Subject"] = subject or ""
    message["Date"] = formatdate(localtime=True)
    message["Message-ID"] = make_msgid(domain=sender_address.split("@")[-1])
    if is_html:
        # Plain-text alternative for clients that do not show HTML
        plain = re.sub(r"<[^>]+>", "", re.sub(r"<br\s*/?>|</p>", "\n", body or "", flags=re.I))
        message.set_content(plain.strip() or " ")
        message.add_alternative(body or "", subtype="html")
    else:
        message.set_content(body or "")

    total = 0
    attached = []
    for name in attachments or []:
        path = resolve_input_path(_project, _session_id, name)
        total += path.stat().st_size
        if total > MAX_ATTACHMENTS_MB * 1024 * 1024:
            raise ValueError(f"Attachments exceed {MAX_ATTACHMENTS_MB} MB in total.")
        mime_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        maintype, subtype = mime_type.split("/", 1)
        message.add_attachment(path.read_bytes(), maintype=maintype, subtype=subtype, filename=path.name)
        attached.append(path.name)

    with smtp_connection(_project) as smtp:
        refused = smtp.send_message(message, from_addr=sender_address, to_addrs=to + cc)

    result = f"Email sent to {', '.join(to)}" + (f" (CC: {', '.join(cc)})" if cc else "")
    if attached:
        result += f" with attachment(s): {', '.join(attached)}"
    if refused:
        result += f". Refused by the server: {', '.join(refused)}"
    return result + "."
