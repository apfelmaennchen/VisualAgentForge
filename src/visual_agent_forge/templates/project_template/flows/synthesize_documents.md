---
name: Synthesize documents
description: A dossier on one question from all documents of a knowledge folder; each document is summarized by Summarize a document, an agent without tools writes the dossier from the overviews alone.
session_history: false
inputs:
  - name: folder
    type: text
    label: Knowledge folder
    description: A folder in knowledge/ whose documents are indexed, e.g. 'knowledge/berufung'
  - name: focus
    type: textarea
    label: Question
    description: The question the dossier answers
  - name: pattern
    type: text
    label: Files
    description: Which files of the folder, e.g. '*.pdf' or '*.*'
    required: false
    default: "*.pdf"
output: dossier
steps:
  # 1. A tool step, no model: the documents of the folder
  - id: list_docs
    type: tool
    tool: list_files
    inputs:
      folder: "{{ inputs.folder }}"
      pattern: "{{ inputs.pattern }}"

  - id: paths
    type: script
    script: file_paths
    execution_mode: python
    inputs:
      files: "{{ steps.list_docs.files }}"

  # 2. Divide: one sub-flow per document. Only its overview comes back
  #    (with_parts: false): the overviews of many documents fit one
  #    context, all their parts might not
  - id: summarize
    type: loop
    over: "{{ steps.paths }}"
    item_var: path
    on_error: collect
    steps:
      - id: one
        type: flow
        flow_ref: summarize_document
        inputs:
          file: "{{ path }}"
          focus: "{{ inputs.focus }}"
          with_parts: false

  # 3. Code puts the overviews under their file names
  - id: sources
    type: script
    script: assemble_sources
    execution_mode: python
    inputs:
      paths: "{{ steps.paths }}"
      results: "{{ steps.summarize }}"

  # 4. Conquer: one agent without tools writes the dossier from them
  - id: dossier
    type: agent
    agent_id: text_summarizer
    task_id: write_dossier
    inputs:
      focus: "{{ inputs.focus }}"
      sources: "{{ steps.sources }}"
---

### Synthesize documents

Divide and conquer over several documents: no model decides what to read.

| Step | Shows |
|---|---|
| `list_docs` | a **tool step**: `list_files` lists the documents of the folder, no model |
| `paths` | inline Python takes their paths |
| `summarize` | a loop runs the flow **Summarize a document** per document (`flow_ref`), with `with_parts: false`: only its overview comes back. `on_error: collect` keeps going past a document that fails |
| `sources` | inline Python puts the overviews under their file names; a failed document is named, not left out |
| `dossier` | an agent without tools writes the dossier (task `write_dossier`): introduction, sections across the sources with the file name on every statement, contradictions, open questions |

Index the folder first (*Knowledge*), then *Flows › Run*: the folder and
your question. Every document costs one model call per part plus one,
the dossier one more: 4 papers took about 7 minutes with gemma4:12b,
under 4 with gemma4:26b (a mixture of experts: faster, and the better dossier).

```python
def file_paths(files):
    return [f["path"] for f in files]


def assemble_sources(paths, results):
    """One section per document; a document that failed is named, so the
    dossier does not quote it and you see which one is missing."""
    parts = []
    for path, result in zip(paths, results):
        name = path.rsplit("/", 1)[-1]
        if isinstance(result, dict) and result.get("error"):
            result = f"_(Not summarized: {result['error']})_"
        parts.append(f"## {name}\n\n{str(result).strip()}")
    return "\n\n".join(parts)
```
