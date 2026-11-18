---
name: Proofread a text
description: Corrects the spelling, grammar and punctuation of a text paragraph by paragraph and shows every change.
session_history: false
inputs:
  - name: text
    type: textarea
    label: Text
output: changes
steps:
  - id: paragraphs
    type: tool
    tool: split_text
    inputs:
      text: "{{ inputs.text }}"
  # One small call per paragraph, without tools and without thinking (agent proofreader)
  - id: corrected
    type: loop
    over: "{{ steps.paragraphs.parts }}"
    item_var: paragraph
    concurrency: 1
    on_error: collect
    steps:
      - id: paragraph_corrected
        type: agent
        agent_id: proofreader
        task_id: proofread_text
        inputs:
          text: "{{ paragraph.text }}"
  - id: text
    type: tool
    tool: merge_texts
    inputs:
      parts: "{{ steps.corrected }}"
      fallbacks: "{{ steps.paragraphs.parts | map(attribute='text') | list }}"
      by: "{{ steps.paragraphs.by }}"
  - id: changes
    type: tool
    tool: compare_texts
    inputs:
      before: "{{ inputs.text }}"
      after: "{{ steps.text.text }}"
---

# Proofread a text

Spelling, grammar and punctuation, nothing else: a step of its own with a
lean agent of its own (`proofreader`: no tools, no thinking), paragraph by
paragraph. Each call sees one paragraph and only this one job; so the
context stays small and even a small model (gemma4:12b) corrects reliably.
Runs alone or as part of other flows (e.g. *Arbeitszeugnis – redigieren*).
Works for texts in any language.

| Step | What happens |
|---|---|
| `paragraphs` | `split_text`: paragraphs; for text from a PDF without blank lines, the lines |
| `corrected` | `proofread_text` per paragraph with the agent `proofreader` |
| `text` | `merge_texts`: put together, without the model's preamble; where an answer is missing, the original stays |
| `changes` | `compare_texts`: every changed sentence before/after, so you see every correction |
