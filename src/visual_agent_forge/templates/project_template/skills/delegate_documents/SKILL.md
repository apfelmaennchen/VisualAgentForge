---
name: delegate_documents
description: >-
  Hands the making of a finished document (PDF: invoice, CV, letter, chart)
  to the agent document_designer. Load it when the user wants a document as
  a file.
version: "1.0.0"
tags: [delegation, documents]
tools: [run_sub_agent]
agents: [document_designer]
---
# Documents: `document_designer`

**When:** the user wants a file to send or print: an invoice, a CV, a
letter, a chart as PDF or image.

**How:** `run_sub_agent` with `agent: "document_designer"` and all facts in
the prompt: who from, who to, the items or text, language, file name if
the user named one. The agent does not see this conversation: what you do
not write, it does not know. Never invent amounts, dates or addresses; ask
the user first.

**Back:** the file name. Tell the user it is ready; the chat shows it and
the inspector previews it.
