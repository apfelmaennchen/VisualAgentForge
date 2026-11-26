Die Flow-Vorlage unten nutzt einen neuen, toolfreien Agenten `source_evaluator` und eine neue Task `evaluate_source` (JSON-Bewertung pro Artikel), damit jeder Schritt klein bleibt. Der Review-Schritt zeigt die Tabelle und lässt Sie die URL-Liste bearbeiten; danach werden die behaltenen URLs in Knowledge aufgenommen (mit Approval, da der Review die Freigabe ist).

````markdown
---
name: "Collect sources"
description: "Freely readable, content-rich articles on a topic, checked and added to Knowledge after your selection."
session_history: false
inputs:
  - name: topic
    type: text
    label: "Topic"
    description: "Das Thema der Quellen."
  - name: queries
    type: list
    label: "Queries"
    description: "Suchanfragen, eine pro Zeile."
  - name: folder
    type: text
    label: "Folder"
    description: "Zielordner in knowledge/"
    default: "quellen"
output: add
steps:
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
  - id: dedupe
    type: script
    script: dedupe
    execution_mode: python
    inputs:
      search: "{{ steps.search }}"
  - id: scrape
    type: loop
    over: "{{ steps.dedupe }}"
    item_var: item
    on_error: collect
    steps:
      - id: page
        type: tool
        tool: scrape_website
        inputs:
          url: "{{ item.url }}"
          max_chars: 8000
  - id: filter
    type: script
    script: merge_pages
    execution_mode: python
    inputs:
      items: "{{ steps.dedupe }}"
      scraped: "{{ steps.scrape }}"
  - id: assess
    type: loop
    over: "{{ steps.filter }}"
    item_var: page
    concurrency: 2
    on_error: collect
    steps:
      - id: eval
        type: agent
        agent_id: source_evaluator
        task_id: evaluate_source
        inputs:
          topic: "{{ inputs.topic }}"
          text: "{{ page.text }}"
  - id: sources
    type: script
    script: join_results
    execution_mode: python
    inputs:
      pages: "{{ steps.filter }}"
      evaluated: "{{ steps.assess }}"
  - id: table
    type: script
    script: make_table
    execution_mode: python
    inputs:
      sources: "{{ steps.sources }}"
  - id: review
    type: hitl
    message: "Bitte prüfe die Quellen und lösche, was nicht aufgenommen werden soll (eine URL pro Zeile)."
    show: "{{ steps.table }}"
    form:
      - name: keep
        type: list
        label: "Zu behaltende URLs"
        default: "{{ steps.sources | map(attribute='url') | list }}"
  - id: add
    type: loop
    over: "{{ steps.review.keep }}"
    item_var: url
    steps:
      - id: add_source
        type: tool
        tool: knowledge_add
        approve: true
        inputs:
          source: "{{ url }}"
          folder: "{{ inputs.folder }}"
---

# Collect sources

Findet frei lesbare, inhaltsstarke Artikel zu einem Thema, prüft sie und nimmt die von Ihnen ausgewählten in Knowledge auf.

Ablauf:
1. Loop über `queries`: Websuche (8 Treffer pro Anfrage).
2. Script: alle Treffer zusammenführen, doppelte URLs entfernen.
3. Loop: `scrape_website` (max 8000 Zeichen); fehlgeschlagene (Paywalls, tote Links) werden gesammelt.
4. Script: Treffer mit gelesenem Text verbinden, alles unter 2000 Zeichen verwerfen.
5. Loop: Agent bewertet jeden Text zum Thema (useful, kind, title, reason).
6. Review: Tabelle (Titel, URL, kind, reason) + Liste `keep`, vorbelegt mit den nützlichen URLs.
7. Loop über `keep`: `knowledge_add` (source = URL, folder = inputs.folder), mit Approval nach dem Review.

```python
def dedupe(search):
    seen = set()
    out = []
    for item in search:
        for r in (item or {}).get("results", []) or []:
            url = r.get("url")
            if not url or url in seen:
                continue
            seen.add(url)
            out.append({"url": url, "title": r.get("title") or "", "snippet": r.get("snippet") or ""})
    return out

def merge_pages(items, scraped):
    out = []
    for item, sc in zip(items, scraped if isinstance(scraped, list) else []):
        if isinstance(sc, str):
            text = sc
        elif isinstance(sc, dict):
            text = sc.get("text") or sc.get("page") or ""
        else:
            text = ""
        if not text or len(text) < 2000:
            continue
        out.append({"url": item["url"], "title": item.get("title") or "", "text": text})
    return out

def join_results(pages, evaluated):
    out = []
    for i, p in enumerate(pages):
        e = evaluated[i] if isinstance(evaluated, list) and i < len(evaluated) else None
        if not isinstance(e, dict) or not e.get("useful"):
            continue
        out.append({
            "url": p["url"],
            "title": e.get("title") or p.get("title") or "",
            "kind": e.get("kind") or "other",
            "reason": e.get("reason") or "",
        })
    return out

def make_table(sources):
    rows = ["| Titel | URL | Art | Begründung |", "| --- | --- | --- | --- |"]
    for s in sources:
        def clean(v): return str(v).replace("|", "/").replace("\n", " ")
        rows.append("| " + " | ".join([clean(s.get("title", "")), clean(s.get("url", "")), clean(s.get("kind", "")), clean(s.get("reason", ""))]) + " |")
    return "\n".join(rows) if len(rows) > 2 else "(keine nützliche Quelle gefunden)"
```
````

````markdown
---
name: evaluate_source
description: "Bewertet einen Artikel zum Thema: nützlich oder nicht, Art, Titel und kurzes Urteil als JSON."
input_variables: [topic, text]
output_format: json
output_schema:
  type: object
  properties:
    useful:
      type: boolean
      description: "true, wenn der Artikel zum Thema passt und inhaltsstark ist"
    kind:
      type: string
      enum: [article, paper, landing, other]
      description: "Art der Quelle"
    title:
      type: string
      description: "Der Titel des Artikels"
    reason:
      type: string
      description: "Ein Satz: warum nützlich oder nicht"
  required: [useful, kind, title, reason]
---
Bewerte den Artikel unten gegen das Thema "{{ topic }}".

Der Artikel:
{{ text }}

Was nützlich ist: inhaltlich stark, zum Thema passend, freier Text ohne Paywall-Aufruf. Abstract- und Landing-Pages sind nicht nützlich. useful=true nur für solche Artikel. Setze kind auf article, paper (wissenschaftliche Publikation), landing oder other. Gib den Titel als title zurück und einen einzigen Satz als reason.
````

````markdown
---
name: "source_evaluator"
model: "default"
max_tool_turns: 0
tools: []
skills: []
options:
  num_ctx: default
  think: false
---
Du bewertest Artikel zu einem Thema. Du hast keine Tools. Antworte nur mit dem geforderten JSON: useful (true/false), kind (article, paper, landing, other), title (Titel des Artikels) und reason (ein Satz in der Sprache des Themas). Nützt den Artikel dem Thema und ist er inhaltsstark, ist useful=true; Abstracts und Landing-Pages sind useful=false. Schreibe keine Erklärungen außerhalb des JSON.
````