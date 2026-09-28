---
name: Summarize a document
description: Reads a knowledge file part by part (no search, nothing skipped), summarizes each part and writes an overview of the whole.
session_history: false
inputs:
  - name: file
    type: text
    label: Document
    description: A file in knowledge/ that is indexed, e.g. 'contracts/terms.pdf' (Knowledge › Files shows the paths)
  - name: focus
    type: text
    label: Focus
    default: the main points
  - name: portion
    type: number
    label: Chunks per part
    description: About 400 tokens each; 12 suits a 12B model with a 32k context
    default: 12
output: report
steps:
  # 1. A tool step, no model: the document's sections, planned as reading
  #    portions of at most `portion` chunks (small sections share one)
  - id: plan
    type: tool
    tool: knowledge_file_outline
    inputs:
      file_path: "{{ inputs.file }}"
      max_chunks: "{{ inputs.portion }}"

  # 2. Per portion: read it (tool step), summarize it (agent without tools)
  - id: parts
    type: loop
    over: "{{ steps.plan.windows }}"
    item_var: window
    concurrency: 1
    on_error: collect
    steps:
      - id: read
        type: tool
        tool: knowledge_fetch_chunks
        inputs:
          first_chunk: "{{ window.first_chunk }}"
          last_chunk: "{{ window.last_chunk }}"
      - id: summary
        type: agent
        agent_id: text_summarizer
        task_id: summarize_section
        inputs:
          document: "{{ inputs.file }}"
          section: "{{ window.title }}"
          focus: "{{ inputs.focus }}"
          text: "{{ steps.read }}"

  # 3. Code puts the parts together, in document order
  - id: joined
    type: script
    script: join_parts
    execution_mode: python
    inputs:
      windows: "{{ steps.plan.windows }}"
      summaries: "{{ steps.parts }}"

  # 4. One overview from the part summaries (they fit the context, the
  #    whole document might not)
  - id: overview
    type: agent
    agent_id: text_summarizer
    task_id: combine_summaries
    inputs:
      document: "{{ inputs.file }}"
      focus: "{{ inputs.focus }}"
      summaries: "{{ steps.joined }}"

  - id: report
    type: script
    script: report
    execution_mode: python
    inputs:
      document: "{{ inputs.file }}"
      overview: "{{ steps.overview }}"
      parts: "{{ steps.joined }}"
---

### Summarize a document

Map-reduce over a document without a model deciding what to read:

| Step | Shows |
|---|---|
| `plan` | a **tool step**: `knowledge_file_outline` plans the reading portions, no model |
| `parts` | a loop over the portions: a tool step reads one (`knowledge_fetch_chunks`), an agent without tools summarizes it |
| `joined`, `report` | inline Python puts the parts and the overview together |
| `overview` | an agent writes the overview from the part summaries |

Index the document first (*Knowledge*), then *Flows › Run*, enter its path.
A long book takes a while: one model call per part plus one.

```python
def join_parts(windows, summaries):
    """The part summaries under their section titles; a part that failed
    is named, not left out silently."""
    sections = []
    for window, summary in zip(windows, summaries):
        if isinstance(summary, dict) and summary.get("error"):
            summary = f"_(This part could not be summarized: {summary['error']})_"
        sections.append(f"## {window['title']}\n\n{str(summary).strip()}")
    return "\n\n".join(sections)


def report(document, overview, parts):
    return f"# {document}\n\n{str(overview).strip()}\n\n---\n\n# Part by part\n\n{parts}"
```
