---
name: email_attachments
description: >-
  Saves and reads email attachments: PDFs, spreadsheets, other files. Load it
  when a mail's attachment matters: an invoice, an offer, a table, a document
  to check or pass on.
version: "1.0.0"
tags: [email]
tools: [imap_read_emails, imap_download_attachments, analyze_pdf_file, analyze_tabular_file]
---
# Email attachments

1. Find the mail with `imap_read_emails`; the list marks mails with
   attachments.
2. `imap_download_attachments` with the mail's `email_id` saves all its
   attachments into the session's work folder and returns the file names.
   Existing files are not overwritten; the returned names are the ones to use.
3. Read a file with the tool for its type, using the returned file name:
   | Type | Tool |
   |---|---|
   | `.pdf` | `analyze_pdf_file` |
   | `.csv`, `.xlsx`, `.xls`, `.ods` | `analyze_tabular_file` |
   | images, other files | not readable here: name the file and its size, the user or another agent takes it from the work folder |
4. Answer what the user asked about the file (amount and due date of an
   invoice, the key points of a contract), not the whole content. Name the
   file you took it from.

A file from the work folder can be attached to a new mail (`email_replies`).
