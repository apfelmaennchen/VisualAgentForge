---
name: Inbox digest
description: The mails of a search (e.g. unread ones) as a short digest, grouped by what they need.
input_variables:
  - search_criteria
output_format: "markdown"
---
Make a digest of my emails matching `{{ search_criteria }}` in INBOX (use the
skill `email_search`; headers first, text only where the subject is not
enough, at most 5 texts).

Group them under these headings, leave out empty groups:

## Needs an answer or action
- **Sender** · subject · date — what is wanted, by when if stated

## Good to know
- **Sender** · subject — one line

## Newsletters and ads
- one line with the senders and the count

End with one line: how many mails, how many you read in full.
