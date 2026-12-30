---
name: Synthesize documents
description: A dossier on one question from all documents of a knowledge folder; each document is summarized by Summarize a document, an agent without tools writes the dossier from the overviews alone.
session_history: false
inputs:
  - name: folder
    type: text
    label: Knowledge folder
    description: A folder of the knowledge base whose documents are indexed, as Collect sources names it, e.g. 'berufung' ('knowledge/berufung' works too)
  - name: focus
    type: textarea
    label: Question
    description: The question the dossier answers
  - name: pattern
    type: text
    label: Files
    description: Which files of the folder, e.g. '*.pdf' or '*.md' (Collect sources saves pages as .md); all by default
    required: false
    default: "*"
  - name: portion
    type: number
    label: Chunks per part
    description: How much of a document one model call reads, about 260 tokens a chunk. Smaller parts give closer summaries and more calls; 18 suits a 12B model with a 32k context. Part, prompt and answer must fit the summarizer's context
    required: false
    default: 18
output: report
steps:
  # 1. A tool step, no model: the documents of the folder
  - id: list_docs
    type: tool
    tool: list_files
    inputs:
      # The folder as Collect sources and Summarize a document name it
      # (inside knowledge/); a path with the prefix is taken as well
      folder: "knowledge/{{ inputs.folder | replace('knowledge/', '', 1) }}"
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
          portion: "{{ inputs.portion }}"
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

  # 5. The dossier's quotes, looked up in the knowledge base: a model
  #    that summarized in another language quoted its own translation
  - id: quotes
    type: script
    script: dossier_quotes
    execution_mode: python
    inputs:
      dossier: "{{ steps.dossier }}"
      paths: "{{ steps.paths }}"

  - id: quote_hits
    type: loop
    over: "{{ steps.quotes }}"
    item_var: quote
    on_error: collect
    steps:
      - id: find
        type: tool
        tool: knowledge_search
        inputs:
          query: "{{ quote.text }}"
          sub_path: "{{ quote.scope }}"
          limit: 10

  # 6. Code checks the dossier against the sources: what a model cannot
  #    vouch for itself
  - id: report
    type: script
    script: check_dossier
    execution_mode: python
    inputs:
      dossier: "{{ steps.dossier }}"
      sources: "{{ steps.sources }}"
      paths: "{{ steps.paths }}"
      results: "{{ steps.summarize }}"
      quotes: "{{ steps.quotes }}"
      hits: "{{ steps.quote_hits }}"
---

### Synthesize documents

Divide and conquer over several documents: no model decides what to read.

| Step | Shows |
|---|---|
| `list_docs` | a **tool step**: `list_files` lists the documents of the folder, no model |
| `paths` | inline Python takes their paths |
| `summarize` | a loop runs the flow **Summarize a document** per document (`flow_ref`), with `with_parts: false`: only its overview comes back. `on_error: collect` keeps going past a document that fails |
| `sources` | inline Python puts the overviews under their file names; a failed document is named, not left out |
| `dossier` | an agent without tools writes the dossier (task `write_dossier`): introduction, sections across the sources with the file name on every statement, contradictions, open questions, and last the sources it did not use, each with why |
| `quotes`, `quote_hits` | inline Python takes the dossier's quotes of three words or more (a quote shortened with "…" in its pieces) with the files named on their line; a **tool step** `knowledge_search` per quote in each file it is cited for (`sub_path` names the file), no model |
| `report` | inline Python checks the dossier and adds a *Check* section: quotes that are in no chunk of the files they are cited for (qwen4 summarized English pages in German and the dossier quoted its translation; a quote across two chunks is reported too), numbers that are in no summary, file names that are no source (page titles with spaces and commas read whole), labels in brackets that are no file name (a made-up source), sources neither cited nor named with a reason, sources cited and still listed as not used, documents that could not be summarized |

Designed with *Build a flow* (qwen3.8:27b drafted it from a request of a
few lines), extended by hand: `with_parts: false` on the sub-flow, the
`write_dossier` wording on open questions, the check, the clean headings in
`sources`. A draft from a small model is a start: run it, read the run
record, ask for a change.

Index the folder first (*Knowledge*), then *Flows › Run*: the folder and
your question. Every document costs one model call per part plus one,
the dossier one more: 4 papers took about 7 minutes with gemma4:12b,
under 4 with gemma4:26b (a mixture of experts: faster, and the better dossier).

```python
import re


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
        text = str(result).strip()
        if text.startswith("# "):
            # The report's own title (the path) under the file name: one heading is enough
            text = text.partition("\n")[2].strip()
        parts.append(f"## {name}\n\n{below(text, 3)}")
    return "\n\n".join(parts)


def below(text, level):
    """The text's headings moved down so the highest is at `level`: an
    overview's "## Key points" under "## a.pdf" would read as a source of
    its own."""
    found = [len(m) for m in re.findall(r"^(#{1,6}) ", text, re.MULTILINE)]
    shift = max(0, level - min(found)) if found else 0
    return re.sub(r"^(#{1,6}) ", lambda m: "#" * shift + m.group(0), text, flags=re.MULTILINE)


# Numbers, with a decimal point or comma (0.16, 0,16, 52.4); minus signs
# and percent signs do not matter for "is it in the sources"
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
FILE = re.compile(r"[\w.-]+\.(?:pdf|docx?|epub|md|txt|html?|pptx|xlsx|csv)\b", re.IGNORECASE)


# A date is one value, however it is written: a dossier wrote 2024-12-06
# for a source's "December 6, 2024", and the check took the "06" for a
# number no summary has
MONTHS = {m: i + 1 for i, m in enumerate((
    "january february march april may june july august september october november december").split())}
MONTHS.update({m: i + 1 for i, m in enumerate((
    "januar februar märz april mai juni juli august september oktober november dezember").split())})
MONTH = "(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + ")"
ISO_DATE = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b")
MONTH_DAY_YEAR = re.compile(MONTH + r"\s+(\d{1,2}),?\s+(\d{4})\b", re.IGNORECASE)
DAY_MONTH_YEAR = re.compile(r"\b(\d{1,2})\.?\s+" + MONTH + r",?\s+(\d{4})\b", re.IGNORECASE)


def _dates(text):
    """The dates of a text as ISO strings, and the text without them."""
    found = set()

    def iso(year, month, day):
        found.add(f"{int(year):04d}-{int(month):02d}-{int(day):02d}")
        return " "

    text = ISO_DATE.sub(lambda m: iso(*m.groups()), text)
    text = MONTH_DAY_YEAR.sub(lambda m: iso(m[3], MONTHS[m[1].lower()], m[2]), text)
    text = DAY_MONTH_YEAR.sub(lambda m: iso(m[3], MONTHS[m[2].lower()], m[1]), text)
    return found, text


def _numbers(text):
    # Single digits are list numbers and counts ("3 studies"), not findings
    found, text = _dates(text)
    for n in NUMBER.findall(FILE.sub(" ", text)):
        n = n.replace(",", ".")
        if len(n.replace(".", "")) > 1:
            found.add(n[1:] if n.startswith("0.") else n)
    return found


def core(name):
    """The part of a file name a model keeps when it shortens it: up to
    the last part with a digit ("behavsci-13-00684-with-cover.pdf" ->
    "behavsci-13-00684"; gpt-oss cited that way), else the name without
    its extension."""
    stem = name.rsplit(".", 1)[0]
    parts = stem.split("-")
    last = max((i for i, part in enumerate(parts) if any(c.isdigit() for c in part)), default=len(parts) - 1)
    return "-".join(parts[:last + 1]).lower()


EXTENSIONS = r"(?:pdf|docx?|epub|md|txt|html?|pptx|xlsx|csv)"
# What a model puts a citation in: brackets or parentheses holding a file name
CITATION = re.compile(r"[\[(]([^\[\]()]*?\." + EXTENSIONS + r"\b[^\[\]()]*)[\])]", re.IGNORECASE)


def unknown_citations(dossier, names):
    """Cited names that are no source. The sources' own names are taken out
    first, whole: page titles hold spaces and commas ("Die Berufung finden
    und glücklich arbeiten - 5ms.ch.md"), and a pattern for one word found
    only their ends ("5ms.ch.md", "willst.md")."""
    text = dossier
    for name in sorted(names, key=len, reverse=True):
        text = re.sub(re.escape(name), " ", text, flags=re.IGNORECASE)
    found = []
    for group in CITATION.findall(text):
        piece = group.strip(" ,;#*`")
        if re.search(r"\." + EXTENSIONS + r"\b", piece, re.IGNORECASE):
            found.append(piece)
    outside = CITATION.sub(" ", text)
    found += FILE.findall(outside)
    known = {n.lower() for n in names}
    return sorted({f for f in found if f.lower() not in known})


# A citation in brackets that is not a link: "[A Source.md]", but also a
# made-up label ("[General Reasoning/Extraction Rule]", qwen3.8 wrote one)
BRACKETS = re.compile(r"\[([^\[\]\n]+)\](?!\()")
# Fenced code written as `{3}: three backticks would end this file's block
CODE = re.compile(r"`{3}.*?`{3}|`[^`\n]*`", re.DOTALL)


def nameless_citations(body, names):
    """Bracketed labels of several words that name no source and no file:
    a source the model made up. Code (placeholders like `[ROLE]` in an
    example prompt) and single words ([1], [x]) are left out."""
    found = []
    for group in BRACKETS.findall(CODE.sub(" ", body)):
        piece = group.strip(" ,;#*`")
        if len(piece.split()) < 2 or re.search(r"\." + EXTENSIONS + r"\b", piece, re.IGNORECASE):
            continue
        if any(core(n) in piece.lower() for n in names):
            continue
        found.append(piece)
    return sorted(set(found))


QUOTE = re.compile(r'"([^"\n]+)"|\u201c([^\u201d\n]+)\u201d|\u201e([^\u201c\u201d\n]+)[\u201c\u201d]')
DASHES = re.compile(r"[\u2010-\u2015\u2212]")


def _plain(text):
    """Text as a quote is compared: no Markdown marks, one kind of quote
    mark and dash, single spaces, lower case."""
    text = DASHES.sub("-", str(text)).replace("\u2019", "'").replace("\u2018", "'")
    text = re.sub(r"[*_`]", "", text)
    return " ".join(text.split()).lower()


def dossier_quotes(dossier, paths):
    """The dossier's quotes of three words or more, one entry per quote and
    file named on its line, with the search scope: that file (among the
    whole folder's hits the right chunk was often missing), or the folder
    for a quote without one. Two-word terms ("required", "auto") are not
    quotes; one shortened with an ellipsis is checked in its pieces."""
    names = {DASHES.sub("-", p.rsplit("/", 1)[-1]): p for p in paths}
    folder = paths[0].rsplit("/", 1)[0] if paths else ""
    out, seen = [], set()
    for line in CODE.sub(" ", str(dossier)).splitlines():
        files = [n for n in names if n.lower() in DASHES.sub("-", line).lower()]
        for m in QUOTE.finditer(line):
            quote = next(g for g in m.groups() if g)
            for piece in re.split(r"\s*(?:\u2026|\.\.\.)\s*", quote):
                piece = piece.strip(" ,.;:")
                if len(piece.split()) < 3 or (piece, tuple(files)) in seen:
                    continue
                seen.add((piece, tuple(files)))
                for name in files or [None]:
                    out.append({"text": piece, "files": files, "scope": names[name] if name else folder})
    return out


def unquoted(quotes, hits):
    """The quotes no search hit holds word for word, as "quote" (file, …):
    a quote is found when one search of its files finds it."""
    found, order = {}, []
    for quote, result in zip(quotes or [], hits or []):
        key = (quote["text"], tuple(quote["files"]))
        if key not in found:
            found[key] = False
            order.append(key)
        chunks = result.get("hits", []) if isinstance(result, dict) else []
        if any(_plain(quote["text"]) in _plain(c.get("text", "")) for c in chunks):
            found[key] = True
    return [f'"{text}"' + (f" ({', '.join(files)})" if files else "")
            for text, files in order if not found[(text, files)]]


def check_dossier(dossier, sources, paths, results, quotes=None, hits=None):
    """What code can check and a model cannot vouch for: every number in
    the dossier is in a summary, every file it cites is a source, every
    source is cited or named in the last section with why it is not used.
    A finding is a place to look, not a proof of an error (a number may be
    written differently)."""
    # gpt-oss writes "behavsci‑13‑00684" with non-breaking hyphens (U+2011),
    # and page titles hold en dashes ("… – The Coach Space.md"): the same
    # name to a reader, not to a pattern, so dossier and names alike
    dashes = re.compile(r"[\u2010-\u2015\u2212]")
    names = [dashes.sub("-", p.rsplit("/", 1)[-1]) for p in paths]
    failed = [n for n, r in zip(names, results) if isinstance(r, dict) and r.get("error")]
    text = dossier
    dossier = dashes.sub("-", str(dossier))
    lower = dossier.lower()
    # The last section: the sources not used, each with a reason (write_dossier)
    cut = lower.rfind("\n## ")
    body, last = (lower[:cut], lower[cut:]) if cut >= 0 else (lower, "")
    unknown = unknown_citations(dossier, names)
    original_cut = dossier.rfind("\n## ")
    nameless = nameless_citations(dossier[:original_cut] if original_cut >= 0 else dossier, names)

    def named(name, text):
        return re.search(re.escape(core(name)) + r"(?!\d)", text)

    used = [n for n in names if n not in failed]
    explained = [n for n in used if not named(n, body) and named(n, last)]
    missing = [n for n in used if not named(n, body) and not named(n, last)]
    # write_dossier: "A source cited above does not belong here"; listed
    # anyway, its reason there contradicts the text
    both = [n for n in used if named(n, body) and named(n, last)] if cut >= 0 else []
    # The names' digits are no findings
    for name in sorted(names, key=len, reverse=True):
        lower = lower.replace(name.lower(), " ").replace(core(name), " ")
    numbers = _numbers(lower)
    unseen = sorted(numbers - _numbers(sources))

    lines = []
    if missing:
        lines.append(f"- Neither cited nor named with a reason: {', '.join(missing)}")
    if explained:
        lines.append(f"- Not cited, named in the last section (its reason is there): {', '.join(explained)}")
    if not missing and not explained:
        lines.append("- Every summarized source is cited.")
    if failed:
        lines.append(f"- Not summarized, so not in the dossier: {', '.join(failed)}")
    if both:
        lines.append(f"- Cited above and also named as not used: {', '.join(both)}")
    if unknown:
        lines.append(f"- Cited, but no source of this run: {', '.join(unknown)}")
    if nameless:
        lines.append(f"- Cited as a source, but no file name: {', '.join(nameless)}")
    if quotes:
        missed = unquoted(quotes, hits)
        count = len({(q["text"], tuple(q["files"])) for q in quotes})
        lines.append(f"- Quotes in no source text (check them): {'; '.join(missed)}" if missed
                     else f"- All {count} quotes are in the sources' text.")
    if unseen:
        lines.append(f"- Numbers in no summary (check them): {', '.join(unseen)}")
    else:
        lines.append(f"- All {len(numbers)} numbers are in the summaries." if numbers
                     else "- No numbers in the dossier.")
    return f"{str(text).strip()}\n\n---\n\n## Check (by code, no model)\n\n" + "\n".join(lines)
```
