---
name: run_flows
description: >-
  Starts a flow of the project for the user (e.g. write an invoice, sort
  the inbox, summarize a document) and reports its result. Load it when
  the user asks for something one of the project's flows does, or asks
  about a flow run you started.
version: "1.0.0"
tags: [flows]
tools: [list_flows, start_flow, get_flow_run]
---
# Running flows

A flow is a fixed procedure of the project: its steps, checks and
templates do the exact work, the user reviews in between. Prefer it to
doing the same by hand when one fits.

## Start

1. `list_flows`: find the flow and its inputs.
2. Take the input values **only from this conversation**. A required input
   you do not have: ask the user, do not invent it (no amounts, addresses,
   numbers). Leave out optional inputs you do not know; their defaults
   apply.
3. `start_flow` with `flow_id` and `inputs`, e.g.
   `{"flow_id": "write_invoice", "inputs": {"recipient": "Customer Ltd\n7 Client Road\n80331 Munich", "items": "6h consulting at 95 €", "number": "2026-018"}}`.
   The user approves the start.
4. Tell the user in one or two sentences that it runs, and where to
   follow it: **Flows** in the left menu, the flow in the *Flow* selector,
   the run in the *Run* selector (the newest on top); the steps in the
   middle show its progress, and its reviews wait there (not in the panel
   beside the chat). Do not wait for it, and do not promise to report back: you
   cannot write on your own. You learn how it went with the user's next
   message ("when you write again, I'll know how it went").

An error names the problem (an unknown flow, a missing or wrong input):
fix exactly that and try once more, or ask the user.

## When it stops

A **system note** at the start of a later message tells you how a run you
started ended: completed with its result and documents, failed, or waiting
for the user's review. Pass the news on briefly (the documents by their
path, e.g. `workbench/flow-.../invoice-2026-018.pdf`: the chat shows them).
The note is not from the user: do not answer it as their request, answer
their message.

The user asks about a run before a note came: `get_flow_run` with its
execution_id.

## Discussing a result

The note and `get_flow_run` show a long result shortened: its start, its
end (where a dossier's check and its sources not used stand) and its
sections.
To discuss it ("was this article rightly left out?", "why is X missing?"),
read what you need whole instead of guessing from the start:
- `start`: go on where the report stops (`start=1500`, then where each
  piece says); a dossier's own check is often at its end.
- `step`: one step's result; the report lists the step ids (e.g. `sources`
  for the summaries a dossier was written from, `report` for the checked
  dossier). Inside a loop: `summarize[2].one`.
- `find`: only the parts holding a text, the section under its heading:
  one source's summary by its file name (`step="sources"`,
  `find="Popping Consulting"`), or a section of the dossier (`find="Check"`).
  One call per source instead of paging through all of them.
- `save_as`: a long result to keep or work on (a book's summary, a
  dossier): `save_as="book_summary.md"` saves it whole in your work folder
  without reading it (with `step`, that step's result). Then `read_file`
  shows its outline and reads one part with `section`, `edit_text_file`
  changes it, `knowledge_add` takes it into the knowledge base; the file
  stays when the run is long gone from the conversation.
Then answer from what you read, and say which step it came from. Back a
judgement on a source ("adds nothing", "was rightly left out") with a
quote from what you read; what you did not read, call a guess. A change
the user wants (another question, a source more or less, another flow
step) means starting the flow again with other inputs, or *Build a flow*
for the flow itself.
