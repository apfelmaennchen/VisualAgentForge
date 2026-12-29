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
output: added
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

  - id: candidates
    type: script
    script: merge_results
    execution_mode: python
    inputs:
      searches: "{{ steps.search }}"

  # Paywalls and dead links fail here: collected, the run goes on. Four
  # at a time: only the network is waited for, no model
  - id: fetch
    type: loop
    over: "{{ steps.candidates }}"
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
      candidates: "{{ steps.candidates }}"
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
      Candidate sources (topic: **{{ inputs.topic }}**):

      | Title | URL | Kind | Reason |
      |---|---|---|---|
      {% for row in steps.rows %}| {{ row.title }} | {{ row.url }} | {{ row.kind }} | {{ row.reason }} |
      {% endfor %}

      **keep** is pre-filled with the sources rated useful (one URL per line).
      Remove every URL you do not want — the remaining ones are added to
      knowledge/**{{ inputs.folder }}**.
    form:
      - name: keep
        type: list
        default: "{{ steps.rows | selectattr('useful') | map(attribute='url') | list }}"

  - id: added
    type: loop
    over: "{{ steps.review.keep }}"
    item_var: url
    # A page that fails to load now is named in the result with its error;
    # by default one failure ended the run and the pages after it were lost
    on_error: collect
    steps:
      - id: knowledge_add
        type: tool
        tool: knowledge_add
        approve: true
        inputs:
          source: "{{ url }}"
          folder: "{{ inputs.folder }}"
---

### Collect sources

Find, read, rate, choose, add: the model only judges, one page at a time.

| Step | Shows |
|---|---|
| `search` | a loop of **tool steps**: one `websearch` per query, no model |
| `candidates` | inline Python merges the hits and drops duplicate URLs |
| `fetch` | a loop of `scrape_website` with `on_error: collect`: a paywall or a dead link is kept as an error entry, the run goes on; `concurrency: 4`, since only the network is waited for (the rating loop gains little from parallel calls: reading a page is the GPU's work, see the model benchmarks) |
| `sources` | inline Python drops the failures and pages under 2,000 characters (abstracts, landing pages) |
| `rated` | one agent call per page (`source_rater`, no tools, no thinking) with a JSON task; `on_error: collect` again |
| `rows`, `review` | a table of all candidates for you; `keep` starts with the useful ones |
| `added` | `knowledge_add` for every URL you kept; `approve: true`, because the review before it is your approval; `on_error: collect`: a page that fails now stays in the result with its error, the others are added |

Designed with *Build a flow* (qwen3.8:27b drafted it from a request of a
few lines), extended by hand: `think: false` on the rater (with thinking,
gemma4:12b spent 500 to 1,200 tokens per page on four fields) and
`on_error: collect` on the rating loop (one bad answer would otherwise
end a long run), shown in the table as *not rated*. The searches are only as good as the queries: broad ones
("calling") find coaching blogs, specific ones ("calling career job open
access full text") articles. Then *Synthesize documents* on the folder
writes a dossier from them.

```python
def merge_results(searches):
    seen = set()
    out = []
    for s in searches or []:
        for r in (s.get("results", []) if isinstance(s, dict) else []):
            url = r.get("url")
            if url and url not in seen:
                seen.add(url)
                out.append(r)
    return out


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
    shown, not rated useful."""
    rows = []
    for i, src in enumerate(sources or []):
        r = rated[i] if i < len(rated or []) and isinstance(rated[i], dict) else {}
        failed = "error" in r
        rows.append({
            "url": src.get("url", ""),
            "title": (None if failed else r.get("title")) or src.get("title") or src.get("url", ""),
            "kind": "?" if failed else r.get("kind", "other"),
            "reason": f"(not rated: {r['error']})" if failed else r.get("reason", ""),
            "useful": False if failed else bool(r.get("useful", False)),
        })
    return rows
```
