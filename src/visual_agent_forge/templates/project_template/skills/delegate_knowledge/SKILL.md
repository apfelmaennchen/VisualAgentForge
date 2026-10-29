---
name: delegate_knowledge
description: >-
  Hands deep work on the project's documents (a whole file, several files,
  a report from the knowledge base) to the agent vaf_knowledge_analyzer. Load it
  when a question needs more than a quick search.
version: "1.0.0"
tags: [delegation, knowledge]
tools: [run_sub_agent]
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

**Back:** a grounded report; it ends with "Knowledge the sub-agent used"
(files, chunks, sections). Answer from it and name those files; the chat
shows them as sources.
