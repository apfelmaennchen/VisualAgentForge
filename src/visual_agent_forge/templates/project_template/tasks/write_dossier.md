---
name: write_dossier
description: "Writes a dossier on one question from the summaries of several documents: introduction, sections across the sources, contradictions, open questions, the sources not used and why."
input_variables:
  - focus
  - sources
output_format: markdown
---
Write a dossier that answers this question:

{{ focus }}

The sources are summaries of documents, each under a `##` heading with the document's file name:

{{ sources }}

The dossier is Markdown, written in the language of the question. Its
headings are in the language of the question too. For a question in
English they are: Contradictions, Open questions, Sources not used; for a
question in another language, the same in that language. It consists of:

1. **Title** with the question as a subtitle.
2. **Introduction** (2–4 sentences): what the sources talk about and what they yield together on the question.
3. **Thematic sections** (one `##` heading each) that run across the sources. Every statement or number is backed by the file name of its source in brackets, copied exactly from that source's heading (never a name of your own).
4. **A section on contradictions** (a `##` heading): where the sources contradict each other or define a term differently, with both file names. If there are none, one sentence saying so.
5. **A section on open questions** (a `##` heading): what the sources together leave open or only hint at on the question, as a short list.
   - Not: "report_2023.pdf says nothing about costs" – another source may cover it, and a document is not meant to cover everything.
   - But: "No source compares the two methods directly." or "Why the effect is weaker in small firms is not explained."
6. **Last, a section on the sources not used** (a `##` heading): every source you did not cite above, one line each: its file name in brackets and in one sentence why it is not used (it only repeats other sources, it is off the question, it is too thin). A source cited above does not belong here. If you cited every source, one sentence saying so. Prefer citing a source that adds something to leaving it out.

Rules:
- Say only what the summaries say; no outside knowledge, nothing added from memory.
- Numbers and names exactly as written in the summaries.
- Do not use documents without a summary as a source.

Last, and most important for the language: write the whole dossier, every heading and sentence, in the language of the question below, also where the summaries are in another language. Keep only technical terms and quotes as they are.

The question: {{ focus }}
