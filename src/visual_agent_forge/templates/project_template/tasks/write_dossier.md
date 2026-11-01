---
name: write_dossier
description: "Writes a dossier on one question from the summaries of several documents: introduction, sections across the sources, contradictions, open questions."
input_variables:
  - focus
  - sources
output_format: markdown
---
Write a dossier that answers the question.

You get:
- {{ focus }} — the question it is about
- {{ sources }} — the summaries of the source documents, each under a heading with its file name

The dossier is Markdown and consists of:

1. **Title** with the question as a subtitle.
2. **Introduction** (2–4 sentences): what the sources talk about and what they yield together on the question.
3. **Thematic sections** (one `##` heading each) that run across the sources. Every statement or number is backed by the file name in brackets, e.g. "(Calling_2021.pdf)".
4. **Contradictions** (`## Contradictions`): where the sources contradict each other, with both file names. If there are none, one sentence saying so.
5. **Open questions** (`## Open questions`): what the sources leave open or only hint at on the question (e.g. a connection no source examines), as a short list – not which document lacks which term.

Rules:
- Say only what the summaries say; no outside knowledge, nothing added from memory.
- Numbers and names exactly as written in the summaries.
- Do not use documents without a summary as a source.
- Write in the language of the question, headings included.
