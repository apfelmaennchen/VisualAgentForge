"""
Visual Agent Forge - Robust & Secure IMAP Email Tools Module
============================================================
Provides a suite of LLM tools for inspecting, searching, downloading,
moving, and managing emails via standard IMAP connections.

License:        SPDX-License-Identifier: MIT
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
Review Status:  Reviewed & Refactored
AI Provenance:  AI-Assisted
"""

import email
import imaplib
import re
from collections.abc import Generator
from contextlib import contextmanager
from email.header import decode_header
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext

MAX_FILE_SIZE_MB = 15


@contextmanager
def imap_connection(project: ProjectContext) -> Generator[imaplib.IMAP4 | imaplib.IMAP4_SSL, None, None]:
    """
    Context manager to safely initialize, authenticate, and cleanly close an IMAP connection.
    Supports both SSL (port 993) and standard connections using project Level-3 env settings.
    """
    server = project.get_env("IMAP_SERVER")
    username = project.get_env("IMAP_USER")
    password = project.get_env("IMAP_PASSWORD")
    port_str = project.get_env("IMAP_PORT")
    use_ssl_str = project.get_env("IMAP_USE_SSL", "true").lower()

    if not all([server, username, password]):
        raise ValueError("Missing required IMAP configuration (IMAP_SERVER, IMAP_USER, IMAP_PASSWORD).")

    use_ssl = use_ssl_str in ("true", "1", "yes")
    default_port = 993 if use_ssl else 143

    try:
        port = int(port_str) if port_str else default_port
    except ValueError:
        port = default_port

    if use_ssl:
        imap = imaplib.IMAP4_SSL(server, port)
    else:
        imap = imaplib.IMAP4(server, port)

    imap.login(username, password)

    try:
        yield imap
    finally:
        try:
            imap.close()
        except Exception:
            pass
        try:
            imap.logout()
        except Exception:
            pass


def _decode_header_str(header_value: str) -> str:
    """Reliably decodes RFC-2047 encoded email headers."""
    if not header_value:
        return ""
    decoded_parts = decode_header(header_value)
    result = []
    for content, encoding in decoded_parts:
        if isinstance(content, bytes):
            result.append(content.decode(encoding or "utf-8", errors="ignore"))
        else:
            result.append(str(content))
    return "".join(result)


def _escape_folder_name(folder_name: str) -> str:
    """Escapes double quotes in folder names to prevent IMAP syntax injection."""
    return folder_name.replace('"', '\\"')


def _parse_folder_name(raw_line: str) -> str:
    """
    Parses raw IMAP LIST responses to extract folder names regardless of hierarchy delimiter.
    Handles responses like: `(\\HasNoChildren) "/" "INBOX/Archive"` or `() "." Drafts`
    """
    pattern = r'\((?P<flags>[^)]*)\)\s+(?P<delimiter>"[^"]*"|\S+)\s+(?P<name>.*)'
    match = re.match(pattern, raw_line)
    if match:
        name = match.group("name").strip()
        if name.startswith('"') and name.endswith('"'):
            name = name[1:-1].replace('\\"', '"')
        return name
    return raw_line.strip()


def _sanitize_filename(filename: str) -> str:
    """Strips path components and illegal characters to prevent directory traversal attacks."""
    clean_name = Path(filename).name
    clean_name = re.sub(r'[\\/*?:"<>|]', "_", clean_name)
    return clean_name or "attachment.bin"


@ollama_tool(
    name="imap_list_folders",
    description=(
        "List all available IMAP mailboxes/folders on the email server. "
        "ONLY use this tool if you need custom folder names or if another tool returns 'folder not found'. "
        "Do NOT call this tool when reading standard emails from INBOX."
    ),
)
def imap_list_folders(
    _project: ProjectContext,
) -> str:
    try:
        with imap_connection(_project) as imap:
            status, folders_data = imap.list()

            if status != "OK" or not folders_data:
                return "No folders found or failed to query mailboxes."

            folder_names = []
            for raw_folder in folders_data:
                if isinstance(raw_folder, bytes):
                    line = raw_folder.decode("utf-8", errors="ignore")
                    folder_names.append(_parse_folder_name(line))

            return "Available folders:\n- " + "\n- ".join(folder_names)

    except Exception as e:
        return f"Failed to list folders: {e!s}"


@ollama_tool(
    name="imap_read_emails",
    description=(
        "DEFAULT action for checking emails. Reads or searches emails directly from INBOX (or specified folder). "
        "Returns email IDs, dates, senders, subjects, and attachment status."
    ),
)
def imap_read_emails(
    _project: ProjectContext,
    folder: Annotated[
        str, Field(default="INBOX", description="Folder or mailbox to read from. Defaults to INBOX.")
    ] = "INBOX",
    search_criteria: Annotated[
        str, Field(default="ALL", description="IMAP search expression like ALL, UNSEEN, or FROM \"john@example.com\"")
    ] = "ALL",
    limit: Annotated[int, Field(default=10, description="Max number of recent emails to fetch")] = 10,
) -> str:
    try:
        with imap_connection(_project) as imap:
            safe_folder = _escape_folder_name(folder)
            status, _ = imap.select(f'"{safe_folder}"', readonly=True)
            if status != "OK":
                return f"Error: Folder '{folder}' could not be selected."

            # Execute search query safely with UTF-8 fallback
            try:
                search_criteria.encode("ascii")
                status, data = imap.search(None, search_criteria)
            except UnicodeEncodeError:
                status, data = imap.search("UTF-8", search_criteria.encode("utf-8"))

            if status != "OK" or not data or not data[0]:
                return f"No emails found matching criteria '{search_criteria}' in folder '{folder}'."

            mail_ids = data[0].split()
            recent_ids = mail_ids[-limit:]

            emails_summary = []
            for mail_id in reversed(recent_ids):
                _, msg_data = imap.fetch(mail_id, "(RFC822.HEADER)")
                for response_part in msg_data:
                    if isinstance(response_part, tuple):
                        msg = email.message_from_bytes(response_part[1])
                        subject = _decode_header_str(msg.get("Subject", "No Subject"))
                        sender = _decode_header_str(msg.get("From", "Unknown Sender"))
                        date = msg.get("Date", "Unknown Date")

                        has_attachment = "multipart" in msg.get_content_type()
                        att_flag = " [Has Attachments]" if has_attachment else ""

                        emails_summary.append(
                            f"ID: {mail_id.decode()}\nDate: {date}\nFrom: {sender}\nSubject: {subject}{att_flag}"
                        )

            return "\n---\n".join(emails_summary) if emails_summary else "No messages retrieved."

    except Exception as e:
        return f"Failed to read emails: {e!s}"


@ollama_tool(
    name="imap_download_attachments",
    description=(
        "Downloads attachments from a specific email ID and saves them in the session's workbench directory. "
        "Returns local filenames so you can pass them directly to other processing tools."
    ),
)
def imap_download_attachments(
    _project: ProjectContext,
    _session_id: str,
    email_id: Annotated[str, Field(description="The unique IMAP email ID")],
    folder: Annotated[
        str, Field(default="INBOX", description="Folder where the email resides")
    ] = "INBOX",
) -> str:
    try:
        # Isolierter Pfad: workbench / <session_id> /
        session_workbench_dir = Path(_project.workbench_dir) / _session_id
        session_workbench_dir.mkdir(parents=True, exist_ok=True)

        with imap_connection(_project) as imap:
            safe_folder = _escape_folder_name(folder)
            status, _ = imap.select(f'"{safe_folder}"', readonly=True)
            if status != "OK":
                return f"Error selecting folder '{folder}'."

            status, data = imap.fetch(email_id, "(RFC822)")
            if status != "OK" or not data or not data[0]:
                return f"Failed to fetch email ID {email_id}."

            raw_email = data[0][1]
            msg = email.message_from_bytes(raw_email)
            downloaded_files = []

            for part in msg.walk():
                if part.get_content_maintype() == "multipart":
                    continue

                filename = part.get_filename()
                content_disposition = str(part.get("Content-Disposition", ""))

                if not filename and "attachment" not in content_disposition.lower():
                    continue

                raw_filename = _decode_header_str(filename) if filename else "attachment.bin"
                safe_filename = _sanitize_filename(raw_filename)

                payload = part.get_payload(decode=True)
                if not payload:
                    continue

                size_mb = len(payload) / (1024 * 1024)
                if size_mb > MAX_FILE_SIZE_MB:
                    return f"Error: Attachment '{safe_filename}' ({size_mb:.1f} MB) exceeds limit of {MAX_FILE_SIZE_MB} MB."

                # Speichern im Session-Ordner
                file_path = session_workbench_dir / safe_filename
                file_path.write_bytes(payload)

                downloaded_files.append(safe_filename)

            if not downloaded_files:
                return f"No attachments extracted from Email ID {email_id}."

            return (
                f"Successfully downloaded attachments from Email ID {email_id} to session workbench ({_session_id}):\n"
                + "\n".join(f"- {f}" for f in downloaded_files)
            )

    except Exception as e:
        return f"Error downloading attachments: {e!s}"


@ollama_tool(
    name="imap_create_folder",
    description="Create a new folder or mailbox on the IMAP server.",
)
def imap_create_folder(
    _project: ProjectContext,
    folder_name: Annotated[str, Field(description="Name of the new folder to create")],
) -> str:
    try:
        with imap_connection(_project) as imap:
            safe_folder = _escape_folder_name(folder_name)
            status, data = imap.create(f'"{safe_folder}"')

            if status == "OK":
                return f"Folder '{folder_name}' created successfully."
            return f"Failed to create folder: {data}"

    except Exception as e:
        return f"Error creating folder: {e!s}"


@ollama_tool(
    name="imap_move_email",
    description="Move an email by ID from a source folder to a target folder.",
)
def imap_move_email(
    _project: ProjectContext,
    email_id: Annotated[str, Field(description="The unique IMAP email ID")],
    target_folder: Annotated[
        str, Field(description="Target folder to move the email into")
    ],
    source_folder: Annotated[
        str, Field(default="INBOX", description="Source folder where the email resides")
    ] = "INBOX",
) -> str:
    try:
        with imap_connection(_project) as imap:
            safe_source = _escape_folder_name(source_folder)
            safe_target = _escape_folder_name(target_folder)

            status, _ = imap.select(f'"{safe_source}"')
            if status != "OK":
                return f"Error: Source folder '{source_folder}' does not exist or cannot be opened."

            status, data = imap.copy(email_id, f'"{safe_target}"')
            if status == "OK":
                # Mark original as deleted
                imap.store(email_id, "+FLAGS", r"(\Deleted)")
                return f"Email ID {email_id} copied successfully to '{target_folder}' and marked for deletion in '{source_folder}'."

            return f"Failed to move email: {data}"

    except Exception as e:
        return f"Error moving email: {e!s}"


@ollama_tool(
    name="imap_set_flags",
    description="Add or remove standard IMAP flags (e.g., \\Seen, \\Answered, \\Flagged) on an email.",
)
def imap_set_flags(
    _project: ProjectContext,
    email_id: Annotated[str, Field(description="The unique IMAP email ID")],
    flag: Annotated[
        Literal["\\Seen", "\\Answered", "\\Flagged", "\\Draft", "\\Deleted"],
        Field(description="The IMAP system flag to apply or remove"),
    ],
    action: Annotated[
        Literal["add", "remove"],
        Field(default="add", description="Operation action: add or remove"),
    ] = "add",
    folder: Annotated[
        str, Field(default="INBOX", description="Folder where the email resides")
    ] = "INBOX",
) -> str:
    try:
        with imap_connection(_project) as imap:
            safe_folder = _escape_folder_name(folder)
            status, _ = imap.select(f'"{safe_folder}"')
            if status != "OK":
                return f"Error selecting folder '{folder}'."

            operation = "+FLAGS" if action == "add" else "-FLAGS"
            status, data = imap.store(email_id, operation, flag)

            if status == "OK":
                return f"Flag '{flag}' successfully {action}ed on Email ID {email_id}."
            return f"Failed to modify flags: {data}"

    except Exception as e:
        return f"Error setting flags: {e!s}"


@ollama_tool(
    name="imap_delete_email",
    description="Delete an email by ID. Attempts to move it to Trash/Papierkorb if available, otherwise marks it as Deleted.",
)
def imap_delete_email(
    _project: ProjectContext,
    email_id: Annotated[str, Field(description="The unique IMAP email ID to delete")],
    folder: Annotated[
        str, Field(default="INBOX", description="Folder where the email resides")
    ] = "INBOX",
) -> str:
    try:
        with imap_connection(_project) as imap:
            safe_folder = _escape_folder_name(folder)

            status, folders_data = imap.list()
            trash_folder = None

            # Attempt auto-detection of trash folder
            if status == "OK" and folders_data:
                trash_candidates = {"trash", "papierkorb", "deleted", "gelöschte elemente"}
                for raw_folder in folders_data:
                    if isinstance(raw_folder, bytes):
                        line = raw_folder.decode("utf-8", errors="ignore")
                        folder_name = _parse_folder_name(line)
                        if folder_name.lower() in trash_candidates:
                            trash_folder = folder_name
                            break

            status, _ = imap.select(f'"{safe_folder}"')
            if status != "OK":
                return f"Error selecting folder '{folder}'."

            # Move to Trash if detected and not already there
            if trash_folder and trash_folder.lower() != folder.lower():
                copy_status, _ = imap.copy(email_id, f'"{_escape_folder_name(trash_folder)}"')
                if copy_status == "OK":
                    imap.store(email_id, "+FLAGS", r"(\Deleted)")
                    return f"Email ID {email_id} moved to trash folder '{trash_folder}'."

            # Fallback: Mark as deleted in current folder
            status, _ = imap.store(email_id, "+FLAGS", r"(\Deleted)")
            if status == "OK":
                return f"Email ID {email_id} marked as deleted in '{folder}'."

            return f"Failed to mark email ID {email_id} for deletion."

    except Exception as e:
        return f"Error deleting email: {e!s}"