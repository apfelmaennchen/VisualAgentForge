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

**Not for it:** text that is already a Markdown file (a draft, a
blueprint, a saved flow result): make the PDF yourself with
`markdown_to_pdf(file_path="…md")`, word for word, if you have the tool.
Handing the text to the agent makes it write everything anew, and a long
text loses parts.

**A change** to a document it made: give the agent the file it kept
(`onepager.typ`) and only the change ("logo top right"), not the whole
content again; it edits that file.

**Back:** the file name. Tell the user it is ready; the chat shows it and
the inspector previews it.
