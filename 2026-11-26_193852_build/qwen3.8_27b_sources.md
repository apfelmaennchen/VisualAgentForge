Der Fehler liegt an der Task: Das Output-Schema hat kein `url`-Feld, aber der Review-Schritt zeigt `s.url`. Ich lege `url` ins Schema und in die Anleitung (der Agent trägt die übergebene URL unverändert ein) – dann hat `steps.evaluate` das Feld, und der Flow bleibt unverändert.

````markdown
---
name: Collect sources
description: >-
  Sucht frei lesbare, inhaltsstarke Artikel zu einem Thema, bewertet sie mit
  einem Agenten, wartet auf die Auswahl der Person und nimmt die gewählten
  Quellen in die Knowledge Base auf.
inputs:
  - name: topic
    type: text
    label: Thema
    description: Wofür die Quellen passen sollen
  - name: queries
    type: list
    label: Suchanfragen (eine pro Zeile)
  - name: folder
    type: text
    label: Zielordner in knowledge/
    default: quellen
output: added
steps:
  - id: search
    type: loop
    over: "{{ inputs.queries }}"
    item_var: query
    on_error: collect
    steps:
      - id: web
        type: tool
        tool: websearch
        inputs:
          query: "{{ query }}"
          max_results: 8
  - id: unique
    type: script
    execution_mode: python
    script: dedupe_results
    inputs:
      passes: "{{ steps.search }}"
  - id: scrape
    type: loop
    over: "{{ steps.unique }}"
    item_var: item
    concurrency: 2
    on_error: collect
    steps:
      - id: read
        type: tool
        tool: scrape_website
        inputs:
          url: "{{ item.url }}"
          max_chars: 8000
  - id: collected
    type: script
    execution_mode: python
    script: collect_texts
    inputs:
      results: "{{ steps.scrape }}"
      urls: "{{ steps.unique | map(attribute='url') | list }}"
  - id: evaluate
    type: loop
    over: "{{ steps.collected }}"
    item_var: item
    concurrency: 2
    steps:
      - id: judge
        type: agent
        agent_id: data_extractor
        task_id: evaluate_source
        inputs:
          topic: "{{ inputs.topic }}"
          url: "{{ item.url }}"
          text: "{{ item.text }}"
  - id: review
    type: hitl
    message: |
      Quellen zu „{{ inputs.topic }}“:

      | Titel | URL | Typ | Grund |
      |---|---|---|---|
      {% for s in steps.evaluate -%}
      | {{ s.title }} | {{ s.url }} | {{ s.kind }} | {{ s.reason }} |
      {% endfor %}
      Lösche in der Liste unten die URLs, die du nicht in Knowledge aufnehmen willst.
    form:
      - name: keep
        type: list
        label: Zu behaltende URLs (eine pro Zeile)
        default: "{{ steps.evaluate | selectattr('useful') | map(attribute='url') | list }}"
  - id: added
    type: loop
    over: "{{ steps.review.keep }}"
    item_var: url
    steps:
      - id: add
        type: tool
        tool: knowledge_add
        approve: true
        inputs:
          source: "{{ url }}"
          folder: "{{ inputs.folder }}"
---

# Collect sources

1. **search**: websearch für jede Suchanfrage, 8 Treffer je Query.
2. **unique**: Script entfernt doppelte URLs und liefert eine Liste `{title, url, snippet}`.
3. **scrape**: liest jeden Treffer (max. 8000 Zeichen); Paywalls und tote Links scheitern pro Eintrag (`on_error: collect`).
4. **collected**: Script verbindet Text und URL und wirft gescheiterte sowie zu kurze Treffer (< 2000 Zeichen, Abstract- und Landing-Pages) aus.
5. **evaluate**: ein Agent (ohne Tools) bewertet jeden Text zum Thema: `useful`, `kind`, `title`, `url`, `reason`.
6. **review**: Tabelle aller Quellen; die keep-Liste ist vorbelegt mit den URLs der nützlichen — die Person streicht, was sie nicht will.
7. **added**: knowledge_add je gewählter URL in den Zielordner; der Review-Schritt davor ist die Freigabe.

```python
def dedupe_results(passes):
    if not isinstance(passes, list):
        raise ValueError("expected a list of search passes, got: %s" % type(passes).__name__)
    seen = {}
    for p in passes:
        if not isinstance(p, dict) or "results" not in p:
            raise ValueError("expected {results: [...]} per pass, got: %r" % (p,))
        for r in p["results"]:
            u = r.get("url")
            if u and u not in seen:
                seen[u] = r
    return list(seen.values())


def collect_texts(results, urls):
    if not isinstance(results, list) or not isinstance(urls, list):
        raise ValueError("expected lists of scraped texts and urls")
    if len(results) != len(urls):
        raise ValueError("results (%d) and urls (%d) do not match" % (len(results), len(urls)))
    out = []
    for text, url in zip(results, urls):
        if isinstance(text, str) and len(text.strip()) >= 2000:
            out.append({"url": url, "text": text})
    return out
```
````

````markdown
---
name: evaluate_source
description: >-
  Bewertet einen Web-Text nach einem Thema: ob er nützlich ist, welche Art
  (article, paper, landing, other) er hat, Titel, URL und ein Grund-Satz.
input_variables:
  - topic
  - url
  - text
output_format: json
output_schema:
  type: object
  properties:
    useful:
      type: boolean
      description: "Passt der Text inhaltlich zum Thema und liefert er Substanz?"
    kind:
      type: string
      enum: [article, paper, landing, other]
      description: "Art des Textes"
    title:
      type: string
      description: "Titel des Textes, wie er im Text steht"
    url:
      type: string
      description: "Die übergebene URL der Quelle, unverändert"
    reason:
      type: string
      description: "Ein Satz: warum der Text passt oder nicht"
  required: [useful, kind, title, url, reason]
---
Bewerte den Text unten nach dem Thema: {{ topic }} (Quelle: {{ url }}).

- useful: true, wenn der Text frei lesbar ist und substanzielle Inhalte zum Thema liefert (kein Abstract, keine Landing-Page).
- kind: article (normaler Artikel), paper (wissenschaftlicher Text), landing (Landing- oder Abstract-Seite), other (sonstiges).
- title: der Titel des Textes, wie er dort steht; falls keiner sichtbar ist, die ersten wenigen Wörter.
- url: die übergebene URL der Quelle, unverändert eintragen.
- reason: ein kurzer Satz, warum der Text zum Thema passt oder nicht.

Beurteile nur, was im Text steht; trage keine eigenen Kenntnisse bei.

Der Text:
{{ text }}
````