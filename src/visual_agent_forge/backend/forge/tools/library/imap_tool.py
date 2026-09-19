"""
Visual Agent Forge - IMAP Email Tools Module
=============================================
Provides a suite of LLM tools for inspecting, searching, downloading,
moving, and managing emails via standard IMAP connections.

License:        SPDX-License-Identifier: MIT
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
Review Status:  Under Review
AI Provenance:  AI-Assisted (Generated via Gemini, refactored, tested and verified manually)
"""

import email
import imaplib
import os
import re
from collections.abc import Generator
from contextlib import contextmanager
from email.header import decode_header
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool

MAX_FILE_SIZE_MB = 10


@contextmanager
def imap_connection() -> Generator[imaplib.IMAP4_SSL, None, None]:
    """
    Context manager to safely initialize and cleanly close the IMAP connection.
    Guarantees that imap.logout() is called even if an exception occurs during execution.
    """
    server = os.getenv("IMAP_SERVER")
    username = os.getenv("IMAP_USER")
    password = os.getenv("IMAP_PASSWORD")
    port_str = os.getenv("IMAP_PORT", "993")

    if not all([server, username, password]):
        raise ValueError("Missing IMAP environment variables (IMAP_SERVER, IMAP_USER, IMAP_PASSWORD).")

    # Safely parse port
    try:
        port = int(port_str)
    except ValueError:
        port = 993

    imap = imaplib.IMAP4_SSL(server, port)
    imap.login(username, password)

    try:
        yield imap
    finally:
        try:
            # Ensure connection is closed and resources are freed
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
    """Escapes double quotes in folder names to prevent IMAP injection errors."""
    return folder_name.replace('"', '\\"')


@ollama_tool(
    name="imap_list_folders",
    description=(
        "List all available IMAP mailboxes/folders on the email server. "
        "ONLY use this tool if you need to know custom folder names or if another tool fails with 'folder not found'. "
        "Do NOT call this tool when just reading default emails from INBOX."
    ),
)
def imap_list_folders() -> str:
    try:
        with imap_connection() as imap:
            status, folders_data = imap.list()

            if status != "OK" or not folders_data:
                return "No folders found or failed to list folders."

            folder_names = []
            for raw_folder in folders_data:
                if isinstance(raw_folder, bytes):
                    # Standard IMAP LIST response typically splits flags, delimiter, and folder name.
                    # We split by the delimiter separator string '"/"' or similar structures.
                    parts = raw_folder.decode("utf-8", errors="ignore").split(' "/" ')
                    if len(parts) > 1:
                        clean_name = parts[-1].strip('"')
                        folder_names.append(clean_name)
                    else:
                        folder_names.append(raw_folder.decode("utf-8", errors="ignore"))

            return "Available folders:\n- " + "\n- ".join(folder_names)

    except Exception as e:
        return f"Failed to list folders: {e!s}"


@ollama_tool(
    name="imap_read_emails",
    description=(
        "DEFAULT action for email checking. Read or search emails directly from the INBOX (or a specified folder). "
        "Returns email IDs, dates, senders, subjects, and attachment indicators. "
        "NOTE: Search values with spaces must be enclosed in quotes (e.g. FROM \"Jürgen Stolzenberg\")."
    ),
)
def imap_read_emails(
    folder: Annotated[
        str, Field(default="INBOX", description="Folder or mailbox to read from. Defaults to INBOX.")
    ] = "INBOX",
    search_criteria: Annotated[
        str, Field(default="ALL", description="IMAP search criteria like ALL, UNSEEN, or FROM \"Stolzenberg\"")
    ] = "ALL",
    limit: Annotated[int, Field(default=10, description="Max number of recent emails to fetch")] = 10,
) -> str:
    try:
        with imap_connection() as imap:
            safe_folder = _escape_folder_name(folder)
            status, _ = imap.select(f'"{safe_folder}"')
            if status != "OK":
                return f"Error: Folder '{folder}' could not be selected."

            # Auto-Fix für fehlende Anführungszeichen (z.B. "FROM Jürgen Stolzenberg" -> 'FROM "Jürgen Stolzenberg"')
            if '"' not in search_criteria:
                parts = search_criteria.split(" ", 1)
                if len(parts) == 2 and parts[0].upper() in ["FROM", "SUBJECT", "TO", "CC", "BCC"]:
                    search_criteria = f'{parts[0]} "{parts[1]}"'

            # Character set handling for IMAP Search (Fallback to UTF-8 if non-ASCII characters exist)
            try:
                # Test if the criteria string is pure ASCII
                search_criteria.encode("ascii")
                status, data = imap.search(None, search_criteria)
            except UnicodeEncodeError:
                # If special characters exist, explicitly use UTF-8
                status, data = imap.search("UTF-8", search_criteria.encode("utf-8"))

            if status != "OK" or not data[0]:
                return f"No emails found matching criteria '{search_criteria}' in folder '{folder}'."

            mail_ids = data[0].split()
            recent_ids = mail_ids[-limit:]

            emails_summary = []
            # Reverse to show newest emails first (assuming standard chronological IMAP ID assignment)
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
                            f"ID: {mail_id.decode()}\nDate: {date}\nFrom: {sender}\nSubject: {subject}{att_flag}\n"
                        )

            return "\n---\n".join(emails_summary) if emails_summary else "No messages retrieved."

    except Exception as e:
        return f"Failed to read emails: {e!s}"


@ollama_tool(
    name="imap_download_attachments",
    description=(
        "Downloads attachments from a specific email ID and saves them locally. "
        "Returns the exact local filenames so you can pass them to file processing tools."
    ),
)
def imap_download_attachments(
    email_id: Annotated[str, Field(description="The unique IMAP email ID")],
    folder: Annotated[str, Field(default="INBOX", description="Folder where the email resides")] = "INBOX",
) -> str:
    try:
        with imap_connection() as imap:
            safe_folder = _escape_folder_name(folder)
            status, _ = imap.select(f'"{safe_folder}"')
            if status != "OK":
                return f"Error selecting folder '{folder}'."

            status, data = imap.fetch(email_id, "(RFC822)")

            if status != "OK" or not data[0]:
                return f"Failed to fetch email ID {email_id}."

            raw_email = data[0][1]
            msg = email.message_from_bytes(raw_email)

            downloaded_files = []

            for part in msg.walk():
                # Überspringe Struktur-Elemente der E-Mail
                if part.get_content_maintype() == "multipart":
                    continue

                filename = part.get_filename()
                content_disposition = str(part.get("Content-Disposition", ""))

                # Prüfen, ob es sich wirklich um einen Anhang handelt
                if not filename and "attachment" not in content_disposition.lower():
                    continue

                if filename:
                    filename = _decode_header_str(filename)
                else:
                    filename = "attachment.bin"

                # Sicherheit: Entferne alle Pfad-Zeichen, um Directory Traversal zu verhindern
                safe_filename = re.sub(r'[\\/*?:"<>|]', "_", filename)

                payload = part.get_payload(decode=True)
                if not payload:
                    continue

                size_mb = len(payload) / (1024 * 1024)
                if size_mb > MAX_FILE_SIZE_MB:
                    return f"Error: Attachment '{safe_filename}' ({size_mb:.1f} MB) exceeds limit of {MAX_FILE_SIZE_MB} MB."

                # Speichere die Datei direkt im aktuellen Arbeitsverzeichnis
                file_path = Path.cwd() / safe_filename

                with open(file_path, "wb") as f:
                    f.write(payload)

                downloaded_files.append(safe_filename)

            if not downloaded_files:
                return f"No attachments extracted from Email ID {email_id}."

            return (
                f"Successfully downloaded attachments from Email ID {email_id}:\n"
                + "\n".join(f"- {f}" for f in downloaded_files)
                + "\n\nYou can now pass these exact filenames to other tools."
            )

    except Exception as e:
        return f"Error downloading attachments: {e!s}"


@ollama_tool(
    name="imap_create_folder",
    description="Create a new folder or mailbox on the IMAP server.",
)
def imap_create_folder(
    folder_name: Annotated[str, Field(description="Name of the new folder to create")],
) -> str:
    try:
        with imap_connection() as imap:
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
    email_id: Annotated[str, Field(description="The unique IMAP email ID")],
    target_folder: Annotated[str, Field(description="Target folder to move the email into")],
    source_folder: Annotated[
        str, Field(default="INBOX", description="Source folder where the email resides")
    ] = "INBOX",
) -> str:
    try:
        with imap_connection() as imap:
            safe_source = _escape_folder_name(source_folder)
            safe_target = _escape_folder_name(target_folder)

            status, _ = imap.select(f'"{safe_source}"')
            if status != "OK":
                return f"Error: Source folder '{source_folder}' does not exist or cannot be opened."

            status, data = imap.copy(email_id, f'"{safe_target}"')
            if status == "OK":
                # Mark original as deleted and expunge.
                # Note: imap.expunge() permanently removes ALL emails marked for deletion in the current folder.
                imap.store(email_id, "+FLAGS", r"(\Deleted)")
                imap.expunge()
                return f"Email ID {email_id} moved successfully from '{source_folder}' to '{target_folder}'."

            return f"Failed to move email: {data}"

    except Exception as e:
        return f"Error moving email: {e!s}"


@ollama_tool(
    name="imap_set_flags",
    description="Add or remove standard IMAP flags like Seen, Answered, or Flagged on an email.",
)
def imap_set_flags(
    email_id: Annotated[str, Field(description="The unique IMAP email ID")],
    flag: Annotated[
        Literal["\\Seen", "\\Answered", "\\Flagged", "\\Draft", "\\Deleted"],
        Field(description="The IMAP system flag to apply or remove"),
    ],
    action: Annotated[
        Literal["add", "remove"], Field(default="add", description="Operation action: add or remove")
    ] = "add",
    folder: Annotated[str, Field(default="INBOX", description="Folder where the email resides")] = "INBOX",
) -> str:
    try:
        with imap_connection() as imap:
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
    description="Delete an email. Moves it to Trash/Papierkorb if available, otherwise permanently expunges it.",
)
def imap_delete_email(
    email_id: Annotated[str, Field(description="The unique IMAP email ID to delete")],
    folder: Annotated[str, Field(default="INBOX", description="Folder where the email resides")] = "INBOX",
) -> str:
    try:
        with imap_connection() as imap:
            safe_folder = _escape_folder_name(folder)

            status, folders_data = imap.list()
            trash_folder = None

            # Attempt to auto-detect the trash folder based on common names
            if status == "OK" and folders_data:
                trash_candidates = ["trash", "papierkorb", "deleted", "gelöschte elemente"]
                for raw_folder in folders_data:
                    if isinstance(raw_folder, bytes):
                        folder_str = raw_folder.decode("utf-8", errors="ignore")
                        clean_name = folder_str.split(' "/" ')[-1].strip('"')
                        if clean_name.lower() in trash_candidates:
                            trash_folder = clean_name
                            break

            status, _ = imap.select(f'"{safe_folder}"')
            if status != "OK":
                return f"Error selecting folder '{folder}'."

            # Move to Trash if found and we aren't already in it
            if trash_folder and trash_folder.lower() != folder.lower():
                copy_status, _ = imap.copy(email_id, f'"{_escape_folder_name(trash_folder)}"')
                if copy_status == "OK":
                    imap.store(email_id, "+FLAGS", r"(\Deleted)")
                    imap.expunge()
                    return f"Email ID {email_id} moved to trash folder '{trash_folder}'."

            # Fallback: permanently delete if no trash folder is available
            status, _ = imap.store(email_id, "+FLAGS", r"(\Deleted)")
            if status == "OK":
                imap.expunge()
                return f"Email ID {email_id} permanently deleted from '{folder}' (no trash folder found)."

            return f"Failed to mark email ID {email_id} for deletion."

    except Exception as e:
        return f"Error deleting email: {e!s}"