---
name: email_search
description: >-
  Finds and reads emails with imap_read_emails: search criteria, headers
  first, text only of the few that matter. Load it when the user asks what
  came in, looks for a mail (sender, subject, date) or wants mails summarized.
version: "1.0.0"
tags: [email]
tools: [imap_read_emails, imap_list_folders, get_current_datetime]
---
# Finding and reading emails

## 1. Search, headers only
Call `imap_read_emails` with `include_body: false` first. It lists the newest
first: ID, date, sender, subject, attachment hint.

| Wanted | `search_criteria` |
|---|---|
| unread | `UNSEEN` |
| from someone | `FROM "anna@example.com"` (a name part works too: `FROM "Miller"`) |
| subject word | `SUBJECT "invoice"` |
| word anywhere | `TEXT "offer"` |
| since a date | `SINCE 01-Sep-2026` (day-Month-year, English month) |
| before a date | `BEFORE 15-Sep-2026` |
| several at once | `UNSEEN FROM "Miller" SINCE 01-Sep-2026` (all must match) |
| one or the other | `OR FROM "anna" FROM "ben"` |
| flagged | `FLAGGED` |

For "today", "this week", "last month": get the date with `get_current_datetime`
first, then use `SINCE`.

Other folder than INBOX: pass `folder`. If a folder is not found, call
`imap_list_folders` once and use the exact name.

## 2. Read only what matters
- Pick the mails that answer the question from the header list.
- Read their text with `search_criteria: "UID <id>"`, `include_body: true`,
  one call per mail, at most 5 mails. More: say how many you left out.
- `limit` is 10 by default, at most 50. For a time span ("this week", "since
  Monday") or "all" use 50, so no mail of the span is left out; if the tool
  says there are more, say how many.

## 3. Answer
- What the request asks for comes first (e.g. ToDos, what can be deleted,
  a summary); this list is the form, not the whole answer.
- Every mail with its **ID and folder** first, so a next request can name
  it: `4711 (INBOX) · 26.10.2026 · sender · subject`, one line each, and one
  sentence on what the mail wants where it helps.
- Say which span you searched ("24.-26.10.2026"), not "today" unless it was.
- A question ("did Anna send the contract?"): answer it first, then the mail
  it comes from.
- Nothing found: say which search you tried, and suggest a wider one.

Reading does not mark mails as seen.
