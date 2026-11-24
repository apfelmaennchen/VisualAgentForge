---
name: delegate_knowledge
description: >-
  Hands deep work on the project's documents (a whole file, several files,
  a report from the knowledge base) to the agent vaf_knowledge_analyzer, or a
  whole book or folder to the flows that read every part. Load it when a
  question needs more than a quick search.
version: "1.0.0"
tags: [delegation, knowledge]
tools: [run_sub_agent, list_flows, start_flow, get_flow_run]
agents: [vaf_knowledge_analyzer]
---
# Knowledge work: `vaf_knowledge_analyzer`

**When:** "summarize the contract", "compare the two offers", "what do our
documents say about X" across many parts. For a quick fact use
`knowledge_search` yourself; its result names the languages of the
documents: put the question in each of them (`alternatives`), since
keywords only match their own language. No fitting hit, try other words once.

**How:** `run_sub_agent` with `agent: "vaf_knowledge_analyzer"`: which files or
folder (paths as Knowledge shows them), the question or focus, and the form
of the answer (a summary, a table, a list of points with sources).

**A whole book, a long file or a whole folder:** the sub-agent reads what
fits its context and searches the rest; these flows read every part. If
`list_flows` shows them (the pack *Text*), offer them and start one with
`start_flow` (skill `run_flows`):
- `summarize_document`: one knowledge file part by part, an overview of
  the whole (a book, a report, a long contract).
- `synthesize_documents`: a dossier on one question from all files of a
  knowledge folder, each source cited, the ones not used named.
- `collect_sources`: finds web pages on a topic and adds the chosen ones
  to the knowledge base (before a dossier, when sources are missing).
They take minutes to an hour. A long result the user wants to keep or
work on: `get_flow_run` with `save_as`, then read it by `section`.

**Back:** a grounded report; it ends with "Knowledge the sub-agent used"
(files, chunks, sections). Answer from it and name those files; the chat
shows them as sources.
