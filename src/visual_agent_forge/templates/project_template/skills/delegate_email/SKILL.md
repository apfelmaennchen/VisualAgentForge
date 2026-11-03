---
name: delegate_email
description: >-
  Hands mailbox work to the agent email_manager: find, summarize, sort or
  answer emails. Load it when the user wants something done in their mailbox.
version: "1.0.0"
tags: [delegation, email]
tools: [run_sub_agent]
agents: [email_manager]
---
# Mail work: `email_manager`

**When:** anything in the user's mailbox: "what came in today", "find the
offer from Miller", "sort the newsletters away", "draft a reply to Anna".
Do not read mails yourself.

**How:** `run_sub_agent` with `agent: "email_manager"` and a complete task:
- what to look for (sender, subject words, time span; "today" as a date),
- what to do (list, summarize, move to folder X, draft a reply saying Y),
- what to return (e.g. "a list: ID and folder, date, sender, subject, one
  line each"). Always ask for the ID and folder of each mail.

**A next step on the same mails** (delete, move, mark, answer): name them
by **ID and folder** from the last result, not by subject:
"Delete the emails 4711 and 4712 in INBOX." `email_manager` does not
remember earlier requests; a subject may fit several mails, an ID only one.

Sending and deleting: ask for **a draft** unless the user clearly asked to
send; the mail tools also ask the user for approval.

**Back:** a short result. Pass on what matters to the user in your words
(IDs only if they help them); keep the IDs and folders for the next step.
