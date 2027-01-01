---
name: Collect sources
description: Finds freely readable, content-rich web pages on a topic, rates each, lets you choose which to keep, and adds them to the knowledge base.
session_history: false
inputs:
  - name: topic
    type: text
    label: Topic
    description: "What the sources should answer, as a question rather than one word, with what does not belong; the rater judges each page against it. E.g. 'What is a calling in the sense of work and how do I find mine? No religious or esoteric pages'"
  - name: queries
    type: list
    label: Search queries (one per line)
    description: "Specific ones find articles, broad ones blogs and sermons: add the field and words of articles (study, research, psychology, open access full text), e.g. 'calling career psychology study'; a bare 'what is a calling' finds coaching blogs and church pages"
  - name: folder
    type: text
    label: Folder in knowledge/
    default: sources
  - name: papers
    type: bool
    label: Also scholarly papers (OpenAlex)
    description: "Also searches OpenAlex, a free catalogue of papers, open access ones only, read from their PDF. An agent turns the topic and the queries above into short English terms for it (shown in the review)"
    required: false
    default: false
output: summary
steps:
  # 1. Tool steps, no model: search per query, then read each hit
  - id: search
    type: loop
    over: "{{ inputs.queries }}"
    item_var: query
    steps:
      - id: web
        type: tool
        tool: websearch
        inputs:
          query: "{{ query }}"
          max_results: 8

  # Optional: OpenAlex wants short English terms as in titles and
  # abstracts, not web queries; one agent call derives them
  - id: derive
    type: condition
    condition: "inputs.papers"
    then:
      - id: derive_queries
        type: agent
        agent_id: data_extractor
        task_id: paper_queries
        inputs:
          topic: "{{ inputs.topic }}"
          queries: "{{ inputs.queries }}"

  - id: paper_queries
    type: script
    script: paper_list
    execution_mode: python
    inputs:
      derived: "{{ steps.derive }}"

  - id: scholar
    type: loop
    over: "{{ steps.paper_queries }}"
    item_var: query
    steps:
      - id: openalex
        type: tool
        tool: openalex_search
        inputs:
          query: "{{ query }}"
          max_results: 8

  # The URLs the knowledge base holds already: not read again
  - id: known
    type: tool
    tool: knowledge_list_files
    inputs:
      folder: ""

  - id: candidates
    type: script
    script: merge_results
    execution_mode: python
    inputs:
      searches: "{{ steps.search }}"
      papers: "{{ steps.scholar }}"
      files: "{{ steps.known.files }}"
      waiting: "{{ steps.known.not_loaded }}"

  # Paywalls and dead links fail here: collected, the run goes on. Four
  # at a time: only the network is waited for, no model
  - id: fetch
    type: loop
    over: "{{ steps.candidates.candidates }}"
    item_var: candidate
    on_error: collect
    concurrency: 4
    steps:
      - id: scrape
        type: tool
        tool: scrape_website
        inputs:
          url: "{{ candidate.url }}"
          max_chars: 8000

  # 2. Code drops what failed and what is too short to be an article
  - id: sources
    type: script
    script: join_and_filter
    execution_mode: python
    inputs:
      candidates: "{{ steps.candidates.candidates }}"
      pages: "{{ steps.fetch }}"

  # 3. One agent call per page; a bad answer is collected, not fatal
  - id: rated
    type: loop
    over: "{{ steps.sources }}"
    item_var: source
    on_error: collect
    steps:
      - id: rate
        type: agent
        agent_id: source_rater
        task_id: rate_source
        inputs:
          topic: "{{ inputs.topic }}"
          url: "{{ source.url }}"
          text: "{{ source.text }}"

  - id: rows
    type: script
    script: review_rows
    execution_mode: python
    inputs:
      sources: "{{ steps.sources }}"
      rated: "{{ steps.rated }}"

  # 4. You choose; only what you keep is added
  - id: review
    type: hitl
    message: |
      Candidate sources (topic: **{{ inputs.topic }}**)
      {% if steps.paper_queries %}
      OpenAlex searched: {{ steps.paper_queries | join(' · ') }}
      {% endif %}
      {% if steps.candidates.known %}
      Left out, in the knowledge base already: {{ steps.candidates.known | join(', ') }}
      {% endif %}
      {% if steps.candidates.waiting %}
      Left out, waiting for a file you upload (Knowledge › Files): {{ steps.candidates.waiting | join(', ') }}
      {% endif %}

      The sources rated useful are ticked. Untick every one you do not want,
      tick others you do; the ticked ones are added to the **folder** in
      knowledge/ below.
    form:
      - name: keep
        type: checklist
        label: Sources
        # None ticked: nothing is added (every candidate was off the topic)
        required: false
        items: "{{ steps.rows }}"
        default: "{{ steps.rows | selectattr('useful') | map(attribute='url') | list }}"
      # Here and not only as an input: restarted from this step, the same
      # candidates can go into another folder without searching again
      - name: folder
        type: text
        label: Folder in knowledge/
        default: "{{ inputs.folder }}"

  - id: added
    type: loop
    over: "{{ steps.review.keep }}"
    item_var: url
    # A page that fails to load now (often a PDF a publisher gives only to
    # browsers) leaves a placeholder in the folder, where you upload the
    # file you downloaded by hand; by default one failure ended the run
    on_error: collect
    steps:
      - id: knowledge_add
        type: tool
        tool: knowledge_add
        approve: true
        inputs:
          source: "{{ url }}"
          folder: "{{ steps.review.folder }}"
          placeholder_if_failed: true
          title: "{{ (steps.rows | selectattr('url', 'equalto', url) | map(attribute='title') | first) or '' }}"

  - id: summary
    type: script
    script: added_summary
    execution_mode: python
    inputs:
      kept: "{{ steps.review.keep }}"
      added: "{{ steps.added }}"
      folder: "{{ steps.review.folder }}"
---

### Collect sources

Find, read, rate, choose, add: the model only judges, one page at a time.

| Step | Shows |
|---|---|
| `search` | a loop of **tool steps**: one `websearch` per query, no model |
| `derive`, `paper_queries`, `scholar` | with *Also scholarly papers* on: a condition runs one agent call (`data_extractor`, task `paper_queries`) that turns the topic and the web queries into 2–4 short English terms as they stand in titles and abstracts (web queries carry words like "open access full text" that OpenAlex does not find), named in the review; then **OpenAlex** (`openalex_search`, open access only), a tool step per query. Off: no model call, an empty list, the loop runs no step |
| `known` | a **tool step**: `knowledge_list_files` gives the URLs the knowledge base holds already, and those waiting for a file |
| `candidates` | inline Python merges the web hits and the papers (a paper by its PDF link, else its page), drops duplicate URLs and those already in the knowledge base (named in the review) |
| `fetch` | a loop of `scrape_website` with `on_error: collect`: a paywall or a dead link is kept as an error entry, the run goes on; `concurrency: 4`, since only the network is waited for (the rating loop gains little from parallel calls: reading a page is the GPU's work, see the model benchmarks) |
| `sources` | inline Python drops the failures and pages under 2,000 characters (abstracts, landing pages) |
| `rated` | one agent call per page (`source_rater`, no tools, no thinking) with a JSON task; `on_error: collect` again |
| `rows`, `review` | a table of all candidates for you; `keep` starts with the useful ones, `folder` with the input: *Restart from* `review` puts other candidates, or the same ones into another folder, without searching and rating again |
| `added` | `knowledge_add` for every URL you kept; `approve: true`, because the review before it is your approval; `on_error: collect`: a page that fails now leaves a placeholder in the folder (`placeholder_if_failed`), the others are added |
| `summary` | inline Python: how many were added, and the ones not loaded with their error; they wait in *Knowledge › Files*, where you upload the file you downloaded by hand |

Designed with *Build a flow* (qwen3.8:27b drafted it from a request of a
few lines), extended by hand: `think: false` on the rater (with thinking,
gemma4:12b spent 500 to 1,200 tokens per page on four fields) and
`on_error: collect` on the rating loop (one bad answer would otherwise
end a long run), shown in the table as *not rated*. The searches are only as good as the queries: broad ones
("calling") find coaching blogs, specific ones ("calling career job open
access full text") articles. Then *Synthesize documents* on the folder
writes a dossier from them.

```python
def paper_list(derived):
    """The derived OpenAlex queries; [] when the condition ran no branch."""
    queries = derived.get("queries") if isinstance(derived, dict) else None
    return [str(q).strip() for q in queries or [] if str(q).strip()]


def _same(url):
    """A URL as compared: no #fragment, no trailing slash (as knowledge_add does)."""
    return str(url or "").split("#", 1)[0].strip().rstrip("/")


def merge_results(searches, papers, files, waiting=None):
    """Web hits and OpenAlex papers in one list, each URL once; a URL the
    knowledge base holds already is left out (knowledge_add would refuse
    it after the page was read and rated) and named, and so is one that
    could not be loaded before and waits for its file (a placeholder)."""
    have = {_same(f["source"]) for f in files or [] if f.get("source")}
    placeheld = {_same(p["url"]) for p in waiting or [] if p.get("url")}
    seen, out, known, held = set(), [], [], []

    def take(title, url):
        key = _same(url)
        if not key or key in seen:
            return
        seen.add(key)
        if key in have:
            known.append(url)
        elif key in placeheld:
            held.append(url)
        else:
            out.append({"title": title or url, "url": url})

    for s in searches or []:
        for r in (s.get("results", []) if isinstance(s, dict) else []):
            take(r.get("title"), r.get("url"))
    for p in papers or []:
        for r in (p.get("results", []) if isinstance(p, dict) else []):
            # The PDF reads as the paper; the landing page is often an abstract
            take(r.get("title"), r.get("pdf_url") or r.get("url"))
    return {"candidates": out, "known": known, "waiting": held}


def added_summary(kept, added, folder):
    """What came of the sources you kept: how many were added, and those
    that could not be loaded, which now wait as placeholders (an error
    entry of the loop)."""
    failed = [(url, r["error"]) for url, r in zip(kept or [], added or [])
              if isinstance(r, dict) and "error" in r]
    where = f"knowledge/{folder}" if folder else "knowledge/"
    lines = [f"Added {len(kept or []) - len(failed)} of {len(kept or [])} sources to {where}."]
    if failed:
        lines += ["", f"{len(failed)} could not be loaded. Each waits as a placeholder in Knowledge › Files "
                  f"({where}): download the file in your browser and upload it there with *Upload file*; "
                  "it keeps the URL as its source.", ""]
        lines += [f"- {url}: {error.split(' · A placeholder waits')[0]}" for url, error in failed]
    return "\n".join(lines)


def join_and_filter(candidates, pages, min_chars=2000):
    """Hits and their text, paired by position; failed pages (error
    entries of the loop) and short ones are left out."""
    out = []
    for i, cand in enumerate(candidates or []):
        page = pages[i] if i < len(pages or []) else None
        if not isinstance(page, str) or len(page) < min_chars:
            continue
        out.append({"title": cand.get("title", ""), "url": cand.get("url", ""), "text": page})
    return out


def review_rows(sources, rated):
    """One row per page; a page whose rating failed (an error entry) is
    shown, not rated useful. value and label are the review's checklist
    row: the URL it adds, and title (a link), site, kind and reason."""
    from urllib.parse import urlparse

    rows = []
    for i, src in enumerate(sources or []):
        r = rated[i] if i < len(rated or []) and isinstance(rated[i], dict) else {}
        failed = "error" in r
        url = src.get("url", "")
        row = {
            "url": url,
            "title": (None if failed else r.get("title")) or src.get("title") or url,
            "kind": "?" if failed else r.get("kind", "other"),
            "reason": f"(not rated: {r['error']})" if failed else r.get("reason", ""),
            "useful": False if failed else bool(r.get("useful", False)),
        }
        # Brackets in a title would end the Markdown link early
        title = str(row["title"]).replace("[", "(").replace("]", ")")
        rated_as = "rated useful" if row["useful"] else "not rated useful"
        row["value"] = url
        # A bracket in the URL could end the link early too
        link = url.replace("(", "%28").replace(")", "%29")
        row["label"] = (f"**[{title}]({link})** · {urlparse(url).netloc} · "
                        f"{row['kind']} · {rated_as}  \n{row['reason']}")
        rows.append(row)
    return rows
```
