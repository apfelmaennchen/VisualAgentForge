---
name: email_replies
description: >-
  Writes and sends emails: replies to a mail, new mails, forwards with
  attachments. Load it when the user wants to answer, write, draft or send
  an email.
version: "1.0.0"
tags: [email]
tools: [imap_read_emails, imap_set_flags, smtp_send_email]
---
# Writing and sending emails

## A reply
1. Read the mail in full: `imap_read_emails` with `search_criteria: "UID <id>"`
   and `include_body: true`.
2. Write the reply:
   - in the language of the mail, the same form of address (Du/Sie, first
     name/last name);
   - it answers what the mail asks, point by point; nothing invented: dates,
     prices and promises only from the user or the mail;
   - short: greeting, 2 to 6 sentences, closing. Sign with the user's name if
     you know it, otherwise leave the signature to the user.
   - subject: `Re: ` + the original subject (not twice).
3. Show the draft: To, Subject, text. Send only when the user asked for
   sending, not for a draft.
4. After sending, set `\Answered` on the original (`imap_set_flags`).

## A new mail
Ask for what is missing (recipient, purpose); then like steps 2 to 3.

## Sending
- `smtp_send_email` with `to_addresses` (a list), `subject`, `body`; plain
  text unless the user wants formatting.
- Attachments: file names from the session's work folder or the knowledge
  folder (e.g. from `imap_download_attachments`).
- Each mail waits for a person's approval. If it is rejected, ask what to
  change; do not send it again unchanged.
- The tool sends a new mail; it is not threaded to the original, which is
  fine for normal replies.
