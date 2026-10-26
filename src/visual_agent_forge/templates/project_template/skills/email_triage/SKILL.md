---
name: email_triage
description: >-
  Sorts the mailbox: flags, marks as read, moves mails into folders, creates
  folders, deletes. Load it when the user wants mails sorted, archived,
  flagged, marked, moved or deleted.
version: "1.0.0"
tags: [email]
tools: [imap_read_emails, imap_list_folders, imap_set_flags, imap_move_email, imap_create_folder, imap_delete_email]
---
# Sorting emails

## Steps
1. Find the mails with `imap_read_emails` (headers only). The IDs you act on
   come from this list, or from the request when it names IDs and their
   folder from an earlier list; then act on those without searching again.
   Never guess an ID.
2. Decide per mail, from sender and subject; read a text only when that is
   not enough.
3. Act in few calls: every tool takes a list of up to 50 IDs. Group the mails
   by what happens to them and make one call per group.
4. Report: how many mails, what happened, where they went.

## Actions
| Wanted | Tool |
|---|---|
| mark as read / unread | `imap_set_flags` flag `\Seen`, action `add` / `remove` |
| mark important | `imap_set_flags` flag `\Flagged` |
| mark as answered | `imap_set_flags` flag `\Answered` |
| move, archive | `imap_move_email` with `target_folder` |
| new folder | `imap_create_folder`, then move |
| delete | `imap_delete_email` (a person approves; it goes to the trash) |

## Rules
- Folder names exactly as the server has them: call `imap_list_folders` once
  before the first move of a conversation. Create a folder only when the
  user asked for it or agreed.
- Several groups, or more than 10 mails: first list what you will do
  (group, count, target), then act. For a clear single request ("archive all
  newsletters from last month"), act right away.
- Delete only when the user said so for these mails. Moving to an archive
  folder is the safer choice when unsure.
