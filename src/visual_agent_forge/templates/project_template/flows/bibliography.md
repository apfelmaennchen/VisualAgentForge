---
name: Bibliography
description: A list of sources for a knowledge folder; an agent without tools reads the first pages of each document for authors, year and title, the URL and the day it was taken come from the index.
session_history: false
inputs:
  - name: folder
    type: text
    label: Knowledge folder
    description: A folder of the knowledge base, e.g. 'papers' ('knowledge/papers' works too); empty for the whole knowledge base
    required: false
    default: ""
  - name: start
    type: number
    label: Chunks read per document
    description: How much of each document's start the agent reads, about 260 tokens a chunk; title, authors and year are usually in the first two or three
    required: false
    default: 3
output: report
steps:
  # 1. A tool step, no model: the files with their URL, date and first heading
  - id: list
    type: tool
    tool: knowledge_list_files
    inputs:
      folder: "{{ inputs.folder | replace('knowledge/', '', 1) }}"

  # 2. Only indexed files can be read; the others are named in the report
  - id: docs
    type: script
    script: readable
    execution_mode: python
    inputs:
      files: "{{ steps.list.files }}"

  # 3. Per document: its first chunks (two tool steps), the data from them
  #    (an agent without tools, one document at a time)
  - id: entries
    type: loop
    over: "{{ steps.docs }}"
    item_var: doc
    concurrency: 1
    on_error: collect
    steps:
      - id: outline
        type: tool
        tool: knowledge_file_outline
        inputs:
          file_path: "{{ doc.path }}"
          max_chunks: "{{ inputs.start }}"
      - id: head
        type: tool
        tool: knowledge_fetch_chunks
        inputs:
          first_chunk: "{{ steps.outline.windows[0].first_chunk }}"
          last_chunk: "{{ steps.outline.windows[0].last_chunk }}"
      - id: entry
        type: agent
        agent_id: data_extractor
        task_id: bibliographic_entry
        inputs:
          file: "{{ doc.path }}"
          heading: "{{ doc.first_heading or '(none)' }}"
          text: "{{ steps.head }}"

  # 4. Code writes the list: the model's fields, the index's URL and date
  - id: report
    type: script
    script: bibliography
    execution_mode: python
    inputs:
      folder: "{{ inputs.folder }}"
      files: "{{ steps.list.files }}"
      docs: "{{ steps.docs }}"
      entries: "{{ steps.entries }}"
      not_loaded: "{{ steps.list.not_loaded }}"
---

### Bibliography

A list of sources without a model deciding what to read or making up a link:

| Step | Shows |
|---|---|
| `list` | a **tool step**: `knowledge_list_files` lists the files with the URL each was taken from, the day, and the first heading, no model |
| `docs` | inline Python keeps the files that are indexed |
| `entries` | a loop per document: `knowledge_file_outline` and `knowledge_fetch_chunks` read its first chunks, the agent `data_extractor` (task `bibliographic_entry`) takes authors, year, title, where it appeared, DOI and kind from them; null for what the text does not say |
| `report` | inline Python writes the list, sorted by the first author: the fields from the model, the URL and the day from the index (a model never writes a link). An entry without a title found in the text shows the first heading or the file name, marked; files that are not indexed, and documents that failed, are named at the end |

Index the folder first (*Knowledge*), then *Flows › Run* with its name.
One model call per document. Check the entries against the documents: the
file name is in each line.

```python
READABLE = {"indexed", "changed"}


def readable(files):
    """The files the index holds chunks of; a changed file is read as indexed."""
    return [f for f in files or [] if f.get("status") in READABLE and f.get("chunks")]


def _authors(names):
    names = [str(n).strip() for n in names or [] if str(n).strip()]
    if len(names) > 6:
        return ", ".join(names[:6]) + " et al."
    return " & ".join([", ".join(names[:-1]), names[-1]]) if len(names) > 1 else (names[0] if names else "")


def _line(doc, entry):
    """One entry: Authors (Year). *Title*. Where. DOI or URL, retrieved day. `file`"""
    title = entry.get("title")
    if not title:
        title = doc.get("first_heading") or doc["path"].rsplit("/", 1)[-1]
        title += " (no title found in the text)"
    parts = []
    authors = _authors(entry.get("authors"))
    parts.append(f"{authors} ({entry.get('year') or 'n.d.'})." if authors else f"({entry.get('year') or 'n.d.'}).")
    parts.append(f"*{title.rstrip('.')}*.")
    if entry.get("published_in"):
        parts.append(f"{str(entry['published_in']).rstrip('.')}.")
    if entry.get("doi"):
        doi = str(entry["doi"]).removeprefix("https://doi.org/").removeprefix("doi:").strip()
        parts.append(f"https://doi.org/{doi}")
    if doc.get("source"):
        retrieved = f", retrieved {doc['retrieved_at']}" if doc.get("retrieved_at") else ""
        parts.append(f"{doc['source']}{retrieved}")
    return " ".join(parts) + f" `{doc['path']}`"


def bibliography(folder, files, docs, entries, not_loaded=None):
    where = f"knowledge/{folder.replace('knowledge/', '', 1).strip('/')}" if folder else "knowledge/"
    lines, failed = [], []
    for doc, entry in zip(docs, entries):
        if not isinstance(entry, dict) or "error" in entry:
            reason = entry.get("error") if isinstance(entry, dict) else entry
            failed.append(f"- `{doc['path']}`: {reason}")
            continue
        first = (entry.get("authors") or [""])[0] or entry.get("title") or doc["path"]
        lines.append((str(first).lower(), _line(doc, entry)))
    out = [f"# Sources in {where}", ""]
    out += [f"- {line}" for _, line in sorted(lines)] or ["No readable documents."]
    unread = [f for f in files or [] if f not in docs]
    # Sources a flow could not load wait for their file (Knowledge › Files)
    waiting = [f"- {p['title'] + ': ' if p.get('title') else ''}{p['url']} (not loaded, waiting for its file)"
               for p in not_loaded or []]
    if unread or waiting:
        out += ["", "## Not read", ""] + [f"- `{f['path']}` ({f['status']})" for f in unread] + waiting
    if failed:
        out += ["", "## Failed", ""] + failed
    return "\n".join(out)
```
