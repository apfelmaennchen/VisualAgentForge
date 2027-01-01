---
name: Summarize a document
description: Reads a knowledge file part by part (no search; only reference lists and a Project Gutenberg license are left out), summarizes each part and writes an overview of the whole.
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
    description: About 260 tokens each; 18 suits a 12B model with a 32k context
    default: 18
  - name: with_parts
    type: bool
    label: Part by part in the report
    description: "Off: the report is the overview alone (for a flow that combines several documents: their overviews fit one context, all parts might not)"
    required: false
    default: true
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

  # 2. The portions with content: a reference list or an e-book's license
  #    costs model calls and says nothing about the focus
  - id: windows
    type: script
    script: content_windows
    execution_mode: python
    inputs:
      windows: "{{ steps.plan.windows }}"

  # 3. Per portion: read it (tool step), summarize it (agent without tools)
  - id: parts
    type: loop
    over: "{{ steps.windows }}"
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

  # 4. Code puts the parts together, in document order
  - id: joined
    type: script
    script: join_parts
    execution_mode: python
    inputs:
      windows: "{{ steps.windows }}"
      summaries: "{{ steps.parts }}"

  # 5. A book's part summaries outgrow any context (Keet's ontology
  #    engineering book: 43,000 tokens of them): too many for one call,
  #    they are combined in groups first. An empty list for most documents
  - id: groups
    type: script
    script: summary_groups
    execution_mode: python
    inputs:
      windows: "{{ steps.windows }}"
      summaries: "{{ steps.parts }}"
      portion: "{{ inputs.portion }}"

  - id: stage
    type: loop
    over: "{{ steps.groups }}"
    item_var: group
    concurrency: 1
    steps:
      - id: combine
        type: agent
        agent_id: text_summarizer
        task_id: combine_summaries
        inputs:
          document: "{{ inputs.file }} ({{ group.label }})"
          focus: "{{ inputs.focus }}"
          summaries: "{{ group.text }}"

  - id: for_overview
    type: script
    script: overview_input
    execution_mode: python
    inputs:
      joined: "{{ steps.joined }}"
      groups: "{{ steps.groups }}"
      staged: "{{ steps.stage }}"

  # 6. One overview from the part summaries, or from the groups' overviews
  - id: overview
    type: agent
    agent_id: text_summarizer
    task_id: combine_summaries
    inputs:
      document: "{{ inputs.file }}"
      focus: "{{ inputs.focus }}"
      summaries: "{{ steps.for_overview }}"

  - id: report
    type: script
    script: report
    execution_mode: python
    inputs:
      document: "{{ inputs.file }}"
      overview: "{{ steps.overview }}"
      with_parts: "{{ inputs.with_parts }}"
      parts: "{{ steps.joined }}"
---

### Summarize a document

Map-reduce over a document without a model deciding what to read:

| Step | Shows |
|---|---|
| `plan` | a **tool step**: `knowledge_file_outline` plans the reading portions, no model |
| `windows` | inline Python leaves out reference lists (`NO_CONTENT`: References, Literaturverzeichnis, …) and the license of a Project Gutenberg e-book: model calls that say nothing about the focus |
| `parts` | a loop over the portions: a tool step reads one (`knowledge_fetch_chunks`), an agent without tools summarizes it |
| `joined`, `report` | inline Python puts the parts and the overview together |
| `groups`, `stage`, `for_overview` | only for a very long document (a book): when the part summaries are more than one call can take (four parts' worth, by *Chunks per part*), inline Python cuts them into groups of that size, an agent combines each group, and the overview is written from those; for other documents `groups` is empty and nothing runs |
| `overview` | an agent writes the overview from the part summaries |

Index the document first (*Knowledge*), then *Flows › Run*, enter its path.
A long book takes a while: one model call per part plus one.

```python
# Sections that are lists of sources, not content (their last heading)
NO_CONTENT = {"references", "reference list", "bibliography", "literature", "works cited",
              "literatur", "literaturverzeichnis", "quellen", "quellenverzeichnis"}


def content_windows(windows):
    """The reading portions without reference lists and without the license
    at the end of a Project Gutenberg e-book ("THE FULL PROJECT GUTENBERG™
    LICENSE": two of 43 parts of Frankenstein, and a small model listed it
    under open questions). A portion is skipped only when every section in
    it is one; mixed ones are read."""
    def is_list(header):
        last = header.split(">")[-1].split("(part")[0].strip(" _*#").lower()
        return last in NO_CONTENT or ("gutenberg" in last and "license" in last)

    return [w for w in windows if not all(is_list(h) for h in (w.get("headers") or [w["title"]]))]


def join_parts(windows, summaries):
    """The part summaries under their section titles; a part that failed
    is named, not left out silently."""
    return "\n\n".join(_summary_texts(windows, summaries))


# One part is sized to the summarizer's context (Chunks per part); the
# overview call takes the summaries of up to this many parts' worth of text
OVERVIEW_PARTS = 4
CHARS_PER_TOKEN = 3.5


def _summary_texts(windows, summaries):
    for window, summary in zip(windows, summaries):
        if isinstance(summary, dict) and summary.get("error"):
            summary = f"_(This part could not be summarized: {summary['error']})_"
        yield f"## {window['title']}\n\n{str(summary).strip()}"


def summary_groups(windows, summaries, portion):
    """[] when the part summaries fit one overview call; else groups of
    them that do, in document order, each with a label naming its parts."""
    limit = OVERVIEW_PARTS * int(portion) * 260 * CHARS_PER_TOKEN
    texts = list(_summary_texts(windows, summaries))
    if sum(len(t) for t in texts) <= limit:
        return []
    groups, current, first = [], [], 1
    for i, text in enumerate(texts, 1):
        if current and sum(len(t) for t in current) + len(text) > limit:
            groups.append((first, i - 1, current))
            current, first = [], i
        current.append(text)
    groups.append((first, len(texts), current))
    return [{"label": f"parts {a}–{b} of {len(texts)}", "text": "\n\n".join(g)} for a, b, g in groups]


def overview_input(joined, groups, staged):
    """The part summaries, or the overview of each group under its label."""
    if not groups:
        return joined
    return "\n\n".join(f"## {g['label'].capitalize()}\n\n{str(o).strip()}" for g, o in zip(groups, staged))


def report(document, overview, parts, with_parts=True):
    head = f"# {document}\n\n{str(overview).strip()}"
    return f"{head}\n\n---\n\n# Part by part\n\n{parts}" if with_parts else head
```
