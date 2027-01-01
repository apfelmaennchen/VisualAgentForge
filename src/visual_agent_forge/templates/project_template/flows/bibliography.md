---
name: Bibliography
description: A list of sources for a knowledge folder; an agent without tools reads the first pages of each document for authors, year and title (unless a person checked them in Knowledge › Files), the URL and the day it was taken come from the index. Duplicates and documents not identified are shown for a review, where the ticked ones are deleted; the others are marked 'needs attention' in Knowledge › Files.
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
  - name: bibtex
    type: bool
    label: Also as BibTeX
    description: Also a .bib file in the run's work folder, for Typst (#bibliography), LaTeX, Pandoc or Zotero
    required: false
    default: false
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

  # 3. Data a person checked in Knowledge › Files is taken as it is; the
  #    other documents are read
  - id: to_read
    type: script
    script: unchecked
    execution_mode: python
    inputs:
      docs: "{{ steps.docs }}"

  # 4. Per document: its first chunks (two tool steps), the data from them
  #    (an agent without tools, one document at a time)
  - id: entries
    type: loop
    over: "{{ steps.to_read }}"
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

  # 5. One entry per document again: the checked data or the model's
  - id: merged
    type: script
    script: merged
    execution_mode: python
    inputs:
      docs: "{{ steps.docs }}"
      read: "{{ steps.entries }}"

  # 6. Code checks the list: duplicates (DOI, arXiv number, URL, title),
  #    documents without a title or anything identifying, a title that
  #    does not fit the file name, documents not read
  - id: review
    type: script
    script: review_rows
    execution_mode: python
    inputs:
      files: "{{ steps.list.files }}"
      docs: "{{ steps.docs }}"
      entries: "{{ steps.merged }}"

  # 7. Only with something found: you tick what is deleted (the duplicates
  #    to drop are ticked), the tool deletes it with its index and URL
  - id: checked
    type: condition
    condition: "steps.review.rows"
    then:
      - id: ask
        type: hitl
        message: |
          {{ steps.review.rows | length }} files of {{ steps.list.files | length }} to check:
          {{ steps.review.summary }}

          Ticked files are **deleted** from the knowledge base with their
          index entries and URLs. The duplicates to drop are ticked, one of
          each group stays; the others are yours to decide. Nothing ticked:
          nothing is deleted. Files you keep are marked **needs attention**
          in *Knowledge › Files*: there you see their chunks and correct
          title, authors, year or URL with the pencil (or confirm them),
          and the next run takes your data.
        form:
          - name: delete
            type: checklist
            label: Delete
            # Nothing ticked is the usual answer: nothing is deleted
            required: false
            items: "{{ steps.review.rows }}"
            default: "{{ steps.review.ticked }}"
      # The review is the approval
      - id: delete
        type: tool
        tool: knowledge_delete
        approve: true
        inputs:
          paths: "{{ steps.ask.delete }}"

  # 8. Knowledge › Files keeps what was read from each file (data a person
  #    saved stays as it is) and marks the files kept with a reason 'needs
  #    attention'; the ones found fine lose an earlier mark
  - id: notes
    type: script
    script: attention
    execution_mode: python
    inputs:
      docs: "{{ steps.docs }}"
      entries: "{{ steps.merged }}"
      flags: "{{ steps.review.flags }}"
      removed: "{{ steps.checked }}"
  - id: mark
    type: tool
    tool: knowledge_metadata
    inputs:
      found: "{{ steps.notes.found }}"
      attention: "{{ steps.notes.attention }}"
      checked: "{{ steps.notes.checked }}"

  # 9. Optional: the same entries as BibTeX, written by code, saved in
  #    the run's work folder
  - id: bib
    type: condition
    condition: "inputs.bibtex"
    then:
      - id: bib_text
        type: script
        script: bibtex
        execution_mode: python
        inputs:
          docs: "{{ steps.docs }}"
          entries: "{{ steps.merged }}"
          flags: "{{ steps.review.flags }}"
          removed: "{{ steps.checked }}"
      - id: bib_file
        type: tool
        tool: write_text_file
        inputs:
          name: "bibliography-{{ (inputs.folder | replace('knowledge/', '', 1) | trim('/') | replace('/', '-')) or 'knowledge' }}.bib"
          text: "{{ steps.bib_text }}"

  # 10. Code writes the list: the model's fields, the index's URL and date
  - id: report
    type: script
    script: bibliography
    execution_mode: python
    inputs:
      folder: "{{ inputs.folder }}"
      files: "{{ steps.list.files }}"
      docs: "{{ steps.docs }}"
      entries: "{{ steps.merged }}"
      not_loaded: "{{ steps.list.not_loaded }}"
      flags: "{{ steps.review.flags }}"
      removed: "{{ steps.checked }}"
      bib: "{{ steps.bib }}"
---

### Bibliography

A list of sources without a model deciding what to read or making up a link:

| Step | Shows |
|---|---|
| `list` | a **tool step**: `knowledge_list_files` lists the files with the URL each was taken from, the day, and the first heading, no model |
| `docs` | inline Python keeps the files that are indexed |
| `to_read` | inline Python leaves out the documents whose data a person saved in *Knowledge › Files* (the pencil): those are taken as they are, no model reads them |
| `entries` | a loop per document: `knowledge_file_outline` and `knowledge_fetch_chunks` read its first chunks, the agent `data_extractor` (task `bibliographic_entry`) takes authors, year, title, where it appeared, DOI and kind from them; null for what the text does not say |
| `merged` | inline Python puts the checked data and the model's entries back in the order of the documents |
| `review` | inline Python checks every file, no model (a file with checked data only for duplicates): **duplicates** (the same DOI, arXiv number, also v1 beside v2 or with a prefix, URL, or title), documents **not identified** (no title found in the text, or neither authors, year nor URL), a **title that does not fit the file name** (two or more telling words in the name, none in the title or first heading), and documents **not read** (not indexed, or their entry failed). Of each duplicate group the file with a URL, then with more chunks, then with the shorter name stays |
| `checked`, `ask`, `delete` | only when the check found something: a review with one row per file to check and its reasons, the duplicates to drop ticked; `knowledge_delete` (with `approve: true`: the review is the approval) deletes the ticked files with their index entries and URLs. Nothing ticked deletes nothing |
| `notes`, `mark` | `knowledge_metadata` keeps what was read from each file in *Knowledge › Files* (shown with the file, filled into its metadata dialog; data a person saved stays as it is) and marks every file kept with a reason **needs attention**, with the reason; a file read without one loses an earlier mark. No approval: notes, the files are not changed |
| `bib`, `bib_text`, `bib_file` | with *Also as BibTeX*: inline Python writes the same entries as BibTeX (`@article` for a paper with a journal, `@book`, `@incollection`, `@techreport`, `@online` for web pages and articles with their URL and day, else `@misc`; keys like `euzenat2012ontology`; deleted files left out, kept ones with ⚠ carry their reasons in `note`), `write_text_file` saves it as `bibliography-<folder>.bib` in the run's work folder; the list names it |
| `report` | inline Python writes the list, sorted by the first author: the fields from the model, the URL and the day from the index (a model never writes a link). An entry without a title found in the text shows the first heading or the file name, marked; files that are not indexed, and documents that failed, are named at the end. Files kept after the review carry ⚠ and their reasons, deleted ones are left out and named under *Removed* |

Index the folder first (*Knowledge*), then *Flows › Run* with its name.
One model call per document. Duplicates by a different title (a PDF and
the HTML page of one paper) are not found: whether two titles mean one
work is a model's guess, the review would tick wrong files. Check the entries against the documents: the
file name is in each line.

```python
import re

READABLE = {"indexed", "changed"}


def readable(files):
    """The files the index holds chunks of; a changed file is read as indexed."""
    return [f for f in files or [] if f.get("status") in READABLE and f.get("chunks")]


def unchecked(docs):
    """The documents to read: no data a person saved for them."""
    return [d for d in docs or [] if not d.get("checked")]


def merged(docs, read):
    """One entry per document: the checked data (marked checked), else the
    model's entry for it, in the order of docs."""
    out, models = [], iter(read or [])
    for doc in docs or []:
        if doc.get("checked"):
            entry = dict(doc["checked"])
            entry["kind"] = entry.get("kind") or "other"
            entry["checked"] = True
            out.append(entry)
        else:
            out.append(next(models, {"error": "no entry"}))
    return out


FIELDS = ("title", "authors", "year", "published_in", "doi", "kind")


def attention(docs, entries, flags, removed=None):
    """What was read from each file (not the checked data, which is kept
    already), the files kept with a reason to mark, the others to unmark."""
    deleted = set((removed or {}).get("deleted") or []) if isinstance(removed, dict) else set()
    notes = {path: "; ".join(reasons) for path, reasons in _after_review(flags, deleted).items()}
    found = {doc["path"]: {k: entry.get(k) for k in FIELDS} for doc, entry in zip(docs or [], entries or [])
             if doc["path"] not in deleted and isinstance(entry, dict) and "error" not in entry
             and not entry.get("checked")}
    return {"found": found, "attention": notes,
            "checked": [d["path"] for d in docs or [] if d["path"] not in notes and d["path"] not in deleted]}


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


ARXIV = re.compile(r"(?<![\d.])(\d{4}\.\d{4,5})(?:v\d+)?(?![\d])")
# Words in file names that say nothing about the work
PLAIN = {"paper", "final", "draft", "version", "article", "full", "text", "download", "preprint", "main", "file",
         "manuscript", "accepted", "camera", "ready", "copy", "document", "pdf", "html", "online", "proceedings",
         "long", "short", "findings", "supplementary", "appendix", "chapter", "book", "slides", "report"}


def _plain(text):
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def _keys(doc, entry):
    """What makes two files the same work: DOI, arXiv number, URL, title."""
    keys = []
    if entry.get("doi"):
        keys.append("doi:" + str(entry["doi"]).lower().removeprefix("https://doi.org/").removeprefix("doi:").strip())
    name = doc["path"].rsplit("/", 1)[-1]
    for text in (name, doc.get("source") or ""):
        keys += ["arxiv:" + m for m in ARXIV.findall(text)]
    if doc.get("source"):
        keys.append("url:" + str(doc["source"]).split("#")[0].rstrip("/").lower())
    title = _plain(entry.get("title"))
    if len(title) >= 12:  # "Introduction" is no work's title
        keys.append("title:" + title)
    return set(keys)


def _misfit(doc, entry):
    """A file name of telling words, none in the title or first heading."""
    stem = doc["path"].rsplit("/", 1)[-1].rsplit(".", 1)[0]
    words = [w for w in re.split(r"[^a-z]+", stem.lower()) if len(w) >= 4 and w not in PLAIN]
    if len(words) < 2:
        return False
    seen = _plain(f"{entry.get('title') or ''} {doc.get('first_heading') or ''}")
    return bool(seen) and not any(w in seen for w in words)


def _title(doc, entry):
    return (entry.get("title") if isinstance(entry, dict) else None) or doc.get("first_heading") or \
        doc["path"].rsplit("/", 1)[-1]


def review_rows(files, docs, entries):
    """One row per file to check, with its reasons; the duplicates to drop ticked."""
    reasons, ticked = {}, []
    read = {doc["path"]: (doc, entry) for doc, entry in zip(docs, entries)
            if isinstance(entry, dict) and "error" not in entry}
    for doc, entry in zip(docs, entries):
        if doc["path"] not in read:
            error = entry.get("error") if isinstance(entry, dict) else entry
            reasons.setdefault(doc["path"], []).append(f"not read: {error}")
    for f in files or []:
        if f["path"] not in read and f not in docs:
            reasons.setdefault(f["path"], []).append(f"not read: {f.get('status')}")
    # Duplicates: files sharing a key are one group (also through a third)
    group = {path: path for path in read}

    def root(path):
        while group[path] != path:
            path = group[path]
        return path
    owner = {}
    for path, (doc, entry) in read.items():
        for key in _keys(doc, entry):
            if key in owner:
                group[root(path)] = root(owner[key])
            else:
                owner[key] = path
    groups = {}
    for path in read:
        groups.setdefault(root(path), []).append(path)
    for paths in groups.values():
        if len(paths) < 2:
            continue
        # The one that stays: with a URL, more chunks, the shorter name
        paths.sort(key=lambda p: (not read[p][0].get("source"), -(read[p][0].get("chunks") or 0), len(p), p))
        keep = paths[0]
        reasons.setdefault(keep, []).append("duplicates: " + ", ".join(paths[1:]) + " (this one stays)")
        for path in paths[1:]:
            reasons.setdefault(path, []).append(f"duplicate of {keep}")
            ticked.append(path)
    for path, (doc, entry) in read.items():
        if entry.get("checked"):
            continue  # a person saved this data: only a duplicate is still worth a look
        if not entry.get("title"):
            reasons.setdefault(path, []).append("no title found in the text")
        elif not entry.get("authors") and not entry.get("year") and not doc.get("source"):
            reasons.setdefault(path, []).append("neither authors, year nor URL")
        if _misfit(doc, entry):
            reasons.setdefault(path, []).append(f"title '{entry.get('title') or doc.get('first_heading')}' "
                                                "does not fit the file name")
    info = {f["path"]: f for f in files or []}
    rows = []
    # Duplicate groups together, then the others by path
    order = sorted(reasons, key=lambda p: (0 if any(r.startswith("dup") for r in reasons[p]) else 1,
                                           _dup_anchor(p, reasons[p]), p))
    for path in order:
        f = info.get(path, {"path": path})
        title = _title(f, read.get(path, (f, {}))[1]).replace("[", "(").replace("]", ")")
        url = f.get("source")
        where = (f"[{url}]({url.replace('(', '%28').replace(')', '%29')})" if url else "no URL")
        rows.append({"value": path, "label": f"**{title}** · `{path}` · {f.get('chunks') or 0} chunks · {where}"
                                             f"  \n⚠ {'; '.join(reasons[path])}"})
    counts = {}
    for path in reasons:
        for r in reasons[path]:
            if r.startswith("duplicates: "):
                continue  # the file that stays is counted with its copies
            kind = ("duplicate to drop" if r.startswith("duplicate of ") else
                    "title does not fit the file name" if "does not fit" in r else r.split(":")[0])
            counts[kind] = counts.get(kind, 0) + 1
    summary = ", ".join(f"{k}: {n}" for k, n in counts.items())
    return {"rows": rows, "ticked": ticked, "flags": reasons, "summary": summary}


def _dup_anchor(path, reasons):
    """Sorts a duplicate group together: the kept file's path."""
    for r in reasons:
        if r.startswith("duplicate of "):
            return r.removeprefix("duplicate of ")
    return path


TYPES = {"book": "book", "chapter": "incollection", "report": "techreport", "web page": "online",
         "article": "online"}
# Characters BibTeX reads as commands; a title with & or % broke the file
TEX = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_",
       "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}
SMALL = {"a", "an", "the", "on", "of", "in", "for", "and", "to", "from", "with", "towards", "toward", "about"}


def _tex(text):
    return "".join(TEX.get(c, c) for c in str(text))


def _ascii(text):
    import unicodedata
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore")
                  .decode().lower())


def _key(entry, doc, taken):
    """euzenat2012ontology: first author's last name, year, first word of
    the title; a key taken already gets a, b, ..."""
    authors = entry.get("authors") or []
    last = _ascii(str(authors[0]).split(",")[0] if "," in str(authors[0]) else str(authors[0]).split()[-1]) \
        if authors and str(authors[0]).split() else ""
    words = [_ascii(w) for w in str(entry.get("title") or "").split()]
    word = next((w for w in words if w and w not in SMALL), "")
    key = (last + _ascii(entry.get("year") or "") + word) or _ascii(doc["path"].rsplit("/", 1)[-1])[:30] or "source"
    if key[0].isdigit():
        key = "s" + key
    final, n = key, 0
    while final in taken:
        final, n = key + "abcdefghijklmnopqrstuvwxyz"[n % 26] * (n // 26 + 1), n + 1
    taken.add(final)
    return final


def _after_review(flags, deleted):
    """The reasons that still hold: a kept file's copies that were deleted
    are no duplicates any more."""
    current = {}
    for path, reasons in (flags or {}).items():
        kept = []
        for r in reasons:
            if r.startswith("duplicates: "):
                left = [p for p in r.removeprefix("duplicates: ").removesuffix(" (this one stays)").split(", ")
                        if p not in deleted]
                if not left:
                    continue
                r = "duplicates: " + ", ".join(left) + " (this one stays)"
            kept.append(r)
        if kept:
            current[path] = kept
    return current


def bibtex(docs, entries, flags=None, removed=None):
    """The entries of the list as BibTeX: fields from the model, URL and
    day from the index, the reasons of a file kept after the review in note."""
    deleted = set((removed or {}).get("deleted") or []) if isinstance(removed, dict) else set()
    flags = _after_review(flags, deleted)
    out, taken = [], set()
    for doc, entry in zip(docs, entries):
        if doc["path"] in deleted or not isinstance(entry, dict) or "error" in entry:
            continue
        kind = entry.get("kind") or "other"
        kind_type = "article" if kind == "paper" and entry.get("published_in") else TYPES.get(kind, "misc")
        fields = []
        if entry.get("authors"):
            fields.append(("author", " and ".join(_tex(a) for a in entry["authors"])))
        fields.append(("title", "{" + _tex(entry.get("title") or doc.get("first_heading")
                                           or doc["path"].rsplit("/", 1)[-1]) + "}"))
        if entry.get("year"):
            fields.append(("year", _tex(entry["year"])))
        if entry.get("published_in"):
            where = {"article": "journal", "incollection": "booktitle", "book": "publisher",
                     "techreport": "institution"}.get(kind_type, "howpublished")
            fields.append((where, _tex(entry["published_in"])))
        if entry.get("doi"):
            fields.append(("doi", str(entry["doi"]).removeprefix("https://doi.org/").removeprefix("doi:").strip()))
        if doc.get("source"):
            fields.append(("url", doc["source"]))
            if doc.get("retrieved_at"):
                fields.append(("urldate", str(doc["retrieved_at"])[:10]))
        notes = [f"file: {doc['path']}"] + [f"check: {r}" for r in flags.get(doc["path"]) or []]
        fields.append(("note", _tex("; ".join(notes))))
        body = ",\n".join(f"  {name} = {{{value}}}" for name, value in fields)
        key = _key(entry, doc, taken)
        out.append((key, f"@{kind_type}{{{key},\n{body}\n}}"))
    return "\n\n".join(text for _, text in sorted(out)) + "\n"


def bibliography(folder, files, docs, entries, not_loaded=None, flags=None, removed=None, bib=None):
    where = f"knowledge/{folder.replace('knowledge/', '', 1).strip('/')}" if folder else "knowledge/"
    # The review's deletion (None when there was nothing to check)
    deleted = set((removed or {}).get("deleted") or []) if isinstance(removed, dict) else set()
    shown, flags = _after_review(flags, deleted), flags or {}
    lines, failed = [], []
    for doc, entry in zip(docs, entries):
        if doc["path"] in deleted:
            continue
        if not isinstance(entry, dict) or "error" in entry:
            reason = entry.get("error") if isinstance(entry, dict) else entry
            failed.append(f"- `{doc['path']}`: {reason}")
            continue
        first = (entry.get("authors") or [""])[0] or entry.get("title") or doc["path"]
        line = _line(doc, entry)
        if shown.get(doc["path"]):
            line += " ⚠ " + "; ".join(shown[doc["path"]])
        lines.append((str(first).lower(), line))
    out = [f"# Sources in {where}", ""]
    if isinstance(bib, dict) and bib.get("path"):
        out += [f"As BibTeX: `{bib['path']}`", ""]
    out += [f"- {line}" for _, line in sorted(lines)] or ["No readable documents."]
    unread = [f for f in files or [] if f not in docs and f["path"] not in deleted]
    # Sources a flow could not load wait for their file (Knowledge › Files)
    waiting = [f"- {p['title'] + ': ' if p.get('title') else ''}{p['url']} (not loaded, waiting for its file)"
               for p in not_loaded or []]
    if unread or waiting:
        out += ["", "## Not read", ""] + [f"- `{f['path']}` ({f['status']})" for f in unread] + waiting
    if failed:
        out += ["", "## Failed", ""] + failed
    if deleted:
        out += ["", "## Removed", ""] + [f"- `{p}`: {'; '.join(flags.get(p) or [])}" for p in sorted(deleted)]
    not_deleted = (removed or {}).get("failed") if isinstance(removed, dict) else None
    if not_deleted:
        out += ["", "## Not removed", ""] + [f"- `{f['path']}`: {f['error']}" for f in not_deleted]
    return "\n".join(out)
```
