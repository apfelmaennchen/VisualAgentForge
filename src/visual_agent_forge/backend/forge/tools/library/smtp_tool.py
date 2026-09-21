"""
Visual Agent Forge - SMTP Email Tools Module
=============================================
Provides LLM tools for sending plain-text and HTML emails with attachments
via standard SMTP connections using project-isolated credentials.

License:        SPDX-License-Identifier: MIT
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
Review Status:  Under Review
AI Provenance:  AI-Assisted
"""

import os
import smtplib
from email.header import Header
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from typing import Annotated, Optional

from pydantic import Field

from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext


def _get_smtp_connection(project: ProjectContext) -> smtplib.SMTP:
    """Initializes, secures (STARTTLS/SSL), and authenticates an SMTP connection."""
    server_host = project.get_env("SMTP_SERVER")
    username = project.get_env("SMTP_USER")
    password = project.get_env("SMTP_PASSWORD")
    port_str = project.get_env("SMTP_PORT", "587")
    use_tls_str = project.get_env("SMTP_USE_TLS", "true").lower()
    use_ssl_str = project.get_env("SMTP_USE_SSL", "false").lower()

    if not all([server_host, username, password]):
        raise ValueError("Missing SMTP environment variables (SMTP_SERVER, SMTP_USER, SMTP_PASSWORD).")

    try:
        port = int(port_str)
    except ValueError:
        port = 587

    use_tls = use_tls_str in ("true", "1", "yes")
    use_ssl = use_ssl_str in ("true", "1", "yes")

    if use_ssl or port == 465:
        smtp = smtplib.SMTP_SSL(server_host, port, timeout=30)
    else:
        smtp = smtplib.SMTP(server_host, port, timeout=30)
        if use_tls:
            smtp.starttls()

    smtp.login(username, password)
    return smtp


@ollama_tool(
    name="smtp_send_email",
    description=(
        "Send an email to one or more recipients with optional attachments and HTML formatting. "
        "Attachments can be specified as simple filenames (located in session workbench) or relative/absolute paths."
    ),
)
def smtp_send_email(
    _project: ProjectContext,
    _session_id: str,  # Injected framework parameter (Session ID)
    to_addresses: Annotated[
        list[str], Field(description="List of recipient email addresses (e.g. ['user@example.com'])")
    ],
    subject: Annotated[str, Field(description="Subject line of the email")],
    body: Annotated[str, Field(description="Email message body text")],
    is_html: Annotated[
        bool, Field(default=False, description="Set to True if the body contains HTML markup")
    ] = False,
    attachments: Annotated[
        Optional[list[str]],
        Field(
            default=None,
            description="Optional list of filenames or paths to attach",
        ),
    ] = None,
    cc_addresses: Annotated[
        Optional[list[str]], Field(default=None, description="Optional list of CC recipient addresses")
    ] = None,
) -> str:
    try:
        sender_email = _project.get_env("SMTP_SENDER_EMAIL") or _project.get_env("SMTP_USER")
        if not sender_email:
            return "Error: Sender email address is not configured (SMTP_SENDER_EMAIL or SMTP_USER missing)."

        msg = MIMEMultipart()
        msg["From"] = sender_email
        msg["To"] = ", ".join(to_addresses)
        msg["Subject"] = Header(subject, "utf-8").encode()

        all_recipients = list(to_addresses)

        if cc_addresses:
            msg["Cc"] = ", ".join(cc_addresses)
            all_recipients.extend(cc_addresses)

        # Attach message body
        mime_type = "html" if is_html else "plain"
        msg.attach(MIMEText(body, mime_type, "utf-8"))

        # Process attachments with session path resolution
        attached_files = []
        if attachments:
            workbench_path = Path(_project.workbench_dir)
            session_workbench_path = workbench_path / _session_id

            for attach_name in attachments:
                raw_path = Path(attach_name)

                # Hierarchische Pfadauflösung:
                # 1. Look in session workbench dir (workbench/<session_id>/<filename>)
                # 2. Look in root workbench dir (workbench/<filename>)
                # 3. Raw / Absolute Path
                if (session_workbench_path / raw_path.name).is_file():
                    file_path = session_workbench_path / raw_path.name
                elif (workbench_path / raw_path.name).is_file():
                    file_path = workbench_path / raw_path.name
                elif raw_path.is_file():
                    file_path = raw_path
                else:
                    return f"Error: Attachment file '{attach_name}' not found in session workbench ({session_workbench_path})."

                file_size_mb = file_path.stat().st_size / (1024 * 1024)
                if file_size_mb > 20:
                    return f"Error: Attachment '{file_path.name}' ({file_size_mb:.1f} MB) exceeds 20 MB limit."

                with open(file_path, "rb") as f:
                    part = MIMEApplication(f.read(), Name=file_path.name)

                part[
                    "Content-Disposition"
                ] = f'attachment; filename="{Header(file_path.name, "utf-8").encode()}"'
                msg.attach(part)
                attached_files.append(file_path.name)

        # Connect and send
        with _get_smtp_connection(_project) as smtp:
            smtp.sendmail(sender_email, all_recipients, msg.as_string())

        attachment_msg = (
            f" with attachments: {', '.join(attached_files)}" if attached_files else ""
        )
        return f"Successfully sent email to {', '.join(to_addresses)}{attachment_msg}."

    except Exception as e:
        return f"Failed to send email via SMTP: {e!s}"