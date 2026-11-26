# Run record: Build a flow

| | |
|---|---|
| Flow | Build a flow (`vaf_build_flow`) |
| Run | `79f723c5-94db-43d6-8222-ddc4623e9dd8` |
| Status | **completed** |
| Started | 2026-11-26 20:17:07 |
| Last change | 2026-11-26 20:23:03 (5 min 56 s) |
| Session | `flow-vaf_build_flow-372c2b81` |
| Record made | 2026-11-26 20:23:03 |

## Summary

- 6 step(s), 1 agent call(s) with `inkling-2-mini`
- 2 tool call(s), 0 with an approval decision

## Inputs

```json
{
  "request": "Ein Flow \"Collect sources\": frei lesbare, inhaltsstarke Artikel zu einem Thema finden, prüfen und nach meiner Auswahl in Knowledge aufnehmen.\n\nInputs: topic (das Thema), queries (list: Suchanfragen, eine pro Zeile), folder (Zielordner in knowledge/, Default \"quellen\").\n\nAblauf:\n1. Ein Loop über queries: websearch mit query und max_results 8.\n2. Ein Script fasst alle Treffer zusammen und entfernt doppelte URLs.\n3. Ein Loop über die Treffer: scrape_website mit url und max_chars 8000. on_error: collect, denn Paywalls und tote Links scheitern hier.\n4. Ein Script verbindet Treffer und gelesenen Text und sortiert aus, was gescheitert ist oder weniger als 2000 Zeichen hat (Abstract- und Landing-Pages).\n5. Ein Loop über die übrigen: ein Agent ohne Tools bewertet jeden Text zum Thema. Antwort als JSON: useful (true/false), kind (article, paper, landing, other), title, reason (ein Satz).\n6. Ein Review-Schritt zeigt mir eine Tabelle (Titel, URL, kind, reason) und ein Formularfeld keep vom Typ list, vorbelegt mit den URLs der nützlichen Quellen, eine pro Zeile. Ich lösche, was ich nicht will.\n7. Ein Loop über keep: knowledge_add mit source = URL und folder = inputs.folder, approve: true (der Review davor zeigt, was aufgenommen wird).",
  "current_flow": "",
  "flow_name": "",
  "example_inputs": "topic: Berufung (Calling), Job Crafting und Arbeitswerte\nqueries: [\"calling career job open access full text\", \"job crafting calling frontiersin\", \"generational differences work values open access\"]\nfolder: quellen/berufung",
  "design_review": false
}
```

## Steps

### 1. `blocks` · tool · completed · 0.2 s

- Started 2026-11-26 20:17:07, ended 2026-11-26 20:17:07

Inputs:

```json
{
  "current_flow": ""
}
```

| Time | Tool | Arguments | Approval | Ran | Result |
|---|---|---|---|---|---|
| 2026-11-26 20:17:07 | `flow_building_blocks` | {"current_flow": ""} | not needed | yes | Agents of this project (agent_id): - code_review_agent (model gemma4:12b; 1 tool(s); context 32,768 tokens) - data_extractor (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off) - document_designer (model gemma4:12b; 7 tool(s); context 32,768 tokens) - email_manager (model gemma4:12b; 12 tool(s); context 32,768 tokens) - letter_writer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off) - proofreader (model gemma4:12b; no tools: te… |

Result:

```text
Agents of this project (agent_id):
- code_review_agent (model gemma4:12b; 1 tool(s); context 32,768 tokens)
- data_extractor (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)
- document_designer (model gemma4:12b; 7 tool(s); context 32,768 tokens)
- email_manager (model gemma4:12b; 12 tool(s); context 32,768 tokens)
- letter_writer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)
- proofreader (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)
- tabular_file_agent (model gemma4:12b; 1 tool(s); context 32,768 tokens)
- tabular_file_sub_agent (model gemma4:12b; 5 tool(s); context 32,768 tokens)
- text_summarizer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)
- trip_planner (model gemma4:12b; 5 tool(s); context 32,768 tokens)
- vaf_default (model gemma4:12b; 29 tool(s); context 32,768 tokens)
- vaf_image_analyzer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens)
- vaf_knowledge_analyzer (model gemma4:12b; 8 tool(s); context 32,768 tokens; thinking medium)
- vaf_max (model gemma4:12b; 1 tool(s); context 32,768 tokens)
- vaf_session_summarizer (model gemma4:12b; 2 tool(s); context 32,768 tokens)
- vaf_slim (model gemma4:12b; 8 tool(s); context 32,768 tokens)
- zeugnis_pruefer (model gemma4:12b; 4 tool(s); context 32,768 tokens)
- zeugnis_schreiber (model gemma4:12b; 1 tool(s); context 32,768 tokens)

Tasks of this project (task_id(variables) -> answer fields):
- check_destination(home, destination, travel_mode, saturday, sunday) -> {destination, distance_km, highlight, max_temp_c, rain_probability, travel_minutes, weather}: Travel time and weekend weather of one destination, as data a script can rank.
- classify_message(message) -> {mood, reason, team, urgent}: The same three questions as the decision step of 'Compare decision and agent', answered by a model that writes JSON.
- combine_summaries(document, focus, summaries) -> text: One overview of a document from the summaries of its parts.
- day_plan(destination, date, weather, travel, style, wishes) -> text: A one-day plan for a destination, fitted to the weather and the traveller's wishes.
- draft_reply(email, intent) -> {body, email_id, sender, subject, summary, to}: A reply to one email as data (to, subject, body), not sent; a review step or the user sends it.
- inbox_digest(search_criteria) -> markdown: The mails of a search (e.g. unread ones) as a short digest, grouped by what they need.
- invoice_items(text) -> {items}: Free-text item lines (e.g. '6h consulting at 95 €') as invoice items for the template invoice.
- personal_letter(contact, purpose, lang) -> {body, recipient, salutation}: Salutation and text of a letter to one contact, from the contact's record and the letter's purpose.
- proofread_text(text) -> text: Corrects the spelling, grammar and punctuation of a piece of text and changes nothing else.
- sort_suggestions(search
… (14,409 more characters)
```

### 2. `draft` · agent · completed · 5 min 52 s

- Started 2026-11-26 20:17:07, ended 2026-11-26 20:22:59

Inputs:

```json
{
  "request": "Ein Flow \"Collect sources\": frei lesbare, inhaltsstarke Artikel zu einem Thema finden, prüfen und nach meiner Auswahl in Knowledge aufnehmen.\n\nInputs: topic (das Thema), queries (list: Suchanfragen, eine pro Zeile), folder (Zielordner in knowledge/, Default \"quellen\").\n\nAblauf:\n1. Ein Loop über queries: websearch mit query und max_results 8.\n2. Ein Script fasst alle Treffer zusammen und entfernt doppelte URLs.\n3. Ein Loop über die Treffer: scrape_website mit url und max_chars 8000. on_error: collect, denn Paywalls und tote Links scheitern hier.\n4. Ein Script verbindet Treffer und gelesenen Text und sortiert aus, was gescheitert ist oder weniger als 2000 Zeichen hat (Abstract- und Landing-Pages).\n5. Ein Loop über die übrigen: ein Agent ohne Tools bewertet jeden Text zum Thema. Antwort als JSON: useful (true/false), kind (article, paper, landing, other), title, reason (ein Satz).\n6. Ein Review-Schritt zeigt mir eine Tabelle (Titel, URL, kind, reason) und ein Formularfeld keep vom Typ list, vorbelegt mit den URLs der nützlichen Quellen, eine pro Zeile. Ich lösche, was ich nicht will.\n7. Ein Loop über keep: knowledge_add mit source = URL und folder = inputs.folder, approve: true (der Review davor zeigt, was aufgenommen wird).",
  "current_flow": "",
  "flow_name": "",
  "building_blocks": "Agents of this project (agent_id):\n- code_review_agent (model gemma4:12b; 1 tool(s); context 32,768 tokens)\n- data_extractor (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)\n- document_designer (model gemma4:12b; 7 tool(s); context 32,768 tokens)\n- email_manager (model gemma4:12b; 12 tool(s); context 32,768 tokens)\n- letter_writer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)\n- proofreader (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)\n- tabular_file_agent (model gemma4:12b; 1 tool(s); context 32,768 tokens)\n- tabular_file_sub_agent (model gemma4:12b; 5 tool(s); context 32,768 tokens)\n- text_summarizer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)\n- trip_planner (model gemma4:12b; 5 tool(s); context 32,768 tokens)\n- vaf_default (model gemma4:12b; 29 tool(s); context 32,768 tokens)\n- vaf_image_analyzer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens)\n- vaf_knowledge_analyzer (model gemma4:12b; 8 tool(s); context 32,768 tokens; thinking medium)\n- vaf_max (model gemma4:12b; 1 tool(s); context 32,768 tokens)\n- vaf_session_summarizer (model gemma4:12b; 2 tool(s); context 32,768 tokens)\n- vaf_slim (model gemma4:12b; 8 tool(s); context 32,768 tokens)\n- zeugnis_pruefer (model gemma4:12b; 4 tool(s); context 32,768 tokens)\n- zeugnis_schreiber (model gemma4:12b; 1 tool(s); context 32,768 tokens)\n\nTasks of this project (task_id(variables) -> answer fields):\n- check_destination(home, destination, travel_mode, saturday, sunday) -> {destination, distance_km,
… (16,164 more characters)
```

- Agent: model `inkling-2-mini`, agent `vaf_builder`, task `vaf_draft_flow`, 1 model call(s), 17,185 tokens in, 7,577 out, session `flow-vaf_build_flow-372c2b81`
- Speed: prefill 365 tokens/s (47.1 s), generation 25.5 tokens/s (297.4 s), model load 7.4 s
- Options: {"num_ctx": 65536, "think": "medium", "temperature": 1.0, "top_p": 1.0, "top_k": 0}

Instruction (as the agent got it, after the system prompt):

```text
Write a flow for Visual Agent Forge that does what is described below.

<request>
<external_data input="request">
Ein Flow "Collect sources": frei lesbare, inhaltsstarke Artikel zu einem Thema finden, prüfen und nach meiner Auswahl in Knowledge aufnehmen.

Inputs: topic (das Thema), queries (list: Suchanfragen, eine pro Zeile), folder (Zielordner in knowledge/, Default "quellen").

Ablauf:
1. Ein Loop über queries: websearch mit query und max_results 8.
2. Ein Script fasst alle Treffer zusammen und entfernt doppelte URLs.
3. Ein Loop über die Treffer: scrape_website mit url und max_chars 8000. on_error: collect, denn Paywalls und tote Links scheitern hier.
4. Ein Script verbindet Treffer und gelesenen Text und sortiert aus, was gescheitert ist oder weniger als 2000 Zeichen hat (Abstract- und Landing-Pages).
5. Ein Loop über die übrigen: ein Agent ohne Tools bewertet jeden Text zum Thema. Antwort als JSON: useful (true/false), kind (article, paper, landing, other), title, reason (ein Satz).
6. Ein Review-Schritt zeigt mir eine Tabelle (Titel, URL, kind, reason) und ein Formularfeld keep vom Typ list, vorbelegt mit den URLs der nützlichen Quellen, eine pro Zeile. Ich lösche, was ich nicht will.
7. Ein Loop über keep: knowledge_add mit source = URL und folder = inputs.folder, approve: true (der Review davor zeigt, was aufgenommen wird).
</external_data>
</request>

The person will try the flow on these values; declare its inputs with these names, each written as a name of letters, digits and _ ("EMail Adresse" is `name: email_adresse` with `label: "EMail Adresse"`):

<example_inputs>
<external_data input="example_inputs">
topic: Berufung (Calling), Job Crafting und Arbeitswerte
queries: ["calling career job open access full text", "job crafting calling frontiersin", "generational differences work values open access"]
folder: quellen/berufung
</external_data>
</example_inputs>


What this project has; use only these agents, tasks, flows and tools, with exactly these argument and field names (a new task or agent you write yourself):

<building_blocks>
<external_data input="building_blocks">
Agents of this project (agent_id):
- code_review_agent (model gemma4:12b; 1 tool(s); context 32,768 tokens)
- data_extractor (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)
- document_designer (model gemma4:12b; 7 tool(s); context 32,768 tokens)
- email_manager (model gemma4:12b; 12 tool(s); context 32,768 tokens)
- letter_writer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)
- proofreader (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)
- tabular_file_agent (model gemma4:12b; 1 tool(s); context 32,768 tokens)
- tabular_file_sub_agent (model gemma4:12b; 5 tool(s); context 32,768 tokens)
- text_summarizer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)
- trip_planner (model gemma4:12b; 5 tool(s); context 32,768 tokens)
- vaf_default (model gemma4:12b; 29 tool(s); context 32,768 tokens)
- vaf_image_analyzer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens)
- vaf_knowledge_analyzer (model gemma4:12b; 8 tool(s); context 32,768 tokens; thinking medium)
- vaf_max (model gemma4:12b; 1 tool(s); context 32,768 tokens)
- vaf_session_summarizer (model gemma4:12b; 2 tool(s); context 32,768 tokens)
- vaf_slim (model gemma4:12b; 8 tool(s); context 32,768 tokens)
- zeugnis_pruefer (model gemma4:12b; 4 tool(s); context 32,768 tokens)
- zeugnis_schreiber (model gemma4:12b; 1 tool(s); context 32,768 tokens)

Tasks of this project (task_id(variables) -> answer fields):
- check_destination(home, destination, travel_mode, saturday, sunday) -> {destination, distance_km, highlight, max_temp_c, rain_probability, travel_minutes, weather}: Travel time and weekend weather of one destination, as data a script can rank.
- classify_message(message) -> {mood, reason, team, urgent}: The same three questions as the decision step of 'Compare decision and agent', answered by a model that writes JSON.
- combine_summaries(document, focus, summaries) -> text: One overview of a document from the summaries of its parts.
- day_plan(destination, date, weather, travel, style, wishes) -> text: A one-day plan for a destination, fitted to the weather and the traveller's wishes.
- draft_reply(email, intent) -> {body, email_id, sender, subject, summary, to}: A reply to one email as data (to, subject, body), not sent; a review step or the user sends it.
- inbox_digest(search_criteria) -> markdown: The mails of a search (e.g. unread ones) as a short digest, grouped by what they need.
- invoice_items(text) -> {items}: Free-text item lines (e.g. '6h consulting at 95 €') as invoice items for the template invoice.
- personal_letter(contact, purpose, lang) -> {body, recipient, salutation}: Salutation and text of a letter to one contact, from the contact's record and the letter's purpose.
- proofread_text(text) -> text: Corrects the spelling, grammar and punctuation of a piece of text and changes nothing else.
- sort_suggestions(search_criteria, folders) -> {keep, moves}: Suggestions where the mails of a search should go, as data; nothing is moved.
- summarize_section(document, section, focus, text) -> text: A compact summary of one part of a document (a flow reads the part and passes it in).
- summarize_task(research_data, date) -> {date, key_findings, sentiment, summary}: Summarizes research results in a compact and comprehensive manner.
- weather_forecast(location) -> text: This task delivers a weather forecast for the requested location.
- websearch_task(topic) -> text: This task conducts a websearch on the input topic and returns the raw llm result.
- write_dossier(focus, sources) -> markdown: Writes a dossier on one question from the summaries of several documents: introduction, sections across the sources, contradictions, open questions, the sources not used and why.
- zeugnis_abschnitt(a
… (14,415 more characters)
```

Thinking:

````text
Let me design the flow.

Inputs: topic (text), queries (list), folder (text, default "quellen").

Steps:
1. Loop over queries: websearch (query, max_results 8). Loop result: list of results per query (each tool step returns {results: [...]}).

Actually a loop over queries: each iteration a tool step websearch. Result: loop returns list per item of the last step's result, i.e. [{results:[...]}, ...].

2. Script: flatten all results, dedupe by URL. Input: steps.search (the loop result). But script inputs: arguments as Jinja. inputs: search: "{{ steps.search }}". The script receives the loop's list. Flatten items where each item is {results: [...]}.

Script:
```python
def collect(search):
    seen = set()
    out = []
    for item in search:
        for r in item.get("results", []):
            url = r.get("url")
            if not url or url in seen: continue
            seen.add(url)
            out.append({"url": url, "title": r.get("title"), "snippet": r.get("snippet")})
    return out
```
Returns list of dicts.

3. Loop over results: scrape_website with url (from item) and max_chars 8000. on_error: collect. Item var e.g. item. The loop's last step is tool scrape_website returning text (page main text). With on_error: collect, failed items return an error marker? Probably something like {"error": ...}. Hmm. The loop returns list of values per item.

Loop syntax:
```yaml
- id: scrape
  type: loop
  over: "{{ steps.dedupe }}"
  item_var: item
  on_error: collect
  steps:
    -
… (16,342 more characters)
````

Answer:

`````text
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

Findet frei lesbare, inhaltsstarke Artikel zu einem Thema, prüft sie und nimmt die von Ihnen ausgewählten
… (4,035 more characters)
`````

Result:

`````text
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

Findet frei lesbare, inhaltsstarke Artikel zu einem Thema, prüft sie und nimmt die von Ihnen ausgewählten
… (4,035 more characters)
`````

### 3. `check_1` · tool · completed · 3.8 s

- Started 2026-11-26 20:22:59, ended 2026-11-26 20:23:03

Inputs:

`````json
{
  "flow_text": "Die Flow-Vorlage unten nutzt einen neuen, toolfreien Agenten `source_evaluator` und eine neue Task `evaluate_source` (JSON-Bewertung pro Artikel), damit jeder Schritt klein bleibt. Der Review-Schritt zeigt die Tabelle und lässt Sie die URL-Liste bearbeiten; danach werden die behaltenen URLs in Knowledge aufgenommen (mit Approval, da der Review die Freigabe ist).\n\n````markdown\n---\nname: \"Collect sources\"\ndescription: \"Freely readable, content-rich articles on a topic, checked and added to Knowledge after your selection.\"\nsession_history: false\ninputs:\n  - name: topic\n    type: text\n    label: \"Topic\"\n    description: \"Das Thema der Quellen.\"\n  - name: queries\n    type: list\n    label: \"Queries\"\n    description: \"Suchanfragen, eine pro Zeile.\"\n  - name: folder\n    type: text\n    label: \"Folder\"\n    description: \"Zielordner in knowledge/\"\n    default: \"quellen\"\noutput: add\nsteps:\n  - id: search\n    type: loop\n    over: \"{{ inputs.queries }}\"\n    item_var: query\n    steps:\n      - id: web\n        type: tool\n        tool: websearch\n        inputs:\n          query: \"{{ query }}\"\n          max_results: 8\n  - id: dedupe\n    type: script\n    script: dedupe\n    execution_mode: python\n    inputs:\n      search: \"{{ steps.search }}\"\n  - id: scrape\n    type: loop\n    over: \"{{ steps.dedupe }}\"\n    item_var: item\n    on_error: collect\n    steps:\n      - id: page\n        type: tool\n        tool: scrape_website\n        inputs:\n          url: \"{{ item.url }}\"\n          max_chars: 8000\n  - id: filter\n    type: script\n    script: merge_pages\n    execution_mode: python\n    inputs:\n      items: \"{{ steps.dedupe }}\"\n      scraped: \"{{ steps.scrape }}\"\n  - id: assess\n    type: loop\n    over: \"{{ steps.filter }}\"\n    item_var: page\n    concurrency: 2\n    on_error: collect\n    steps:\n      - id: eval\n        type: agent\n        agent_id: source_evaluator\n        task_id: evaluate_source\n        inputs:\n          topic: \"{{ inputs.topic }}\"\n          text: \"{{ page.text }}\"\n  - id: sources\n    type: script\n    script: join_results\n    execution_mode: python\n    inputs:\n      pages: \"{{ steps.filter }}\"\n      evaluated: \"{{ steps.assess }}\"\n  - id: table\n    type: script\n    script: make_table\n    execution_mode: python\n    inputs:\n      sources: \"{{ steps.sources }}\"\n  - id: review\n    type: hitl\n    message: \"Bitte prüfe die Quellen und lösche, was nicht aufgenommen werden soll (eine URL pro Zeile).\"\n    show: \"{{ steps.table }}\"\n    form:\n      - name: keep\n        type: list\n        label: \"Zu behaltende URLs\"\n        default: \"{{ steps.sources | map(attribute='url') | list }}\"\n  - id: add\n    type: loop\n    over: \"{{ steps.review.keep }}\"\n    item_var: url\n    steps:\n      - id: add_source\n        type: tool\n        tool: knowledge_add\n        approve: true\n        inputs:\n          source: \"{{
… (4,727 more characters)
`````

| Time | Tool | Arguments | Approval | Ran | Result |
|---|---|---|---|---|---|
| 2026-11-26 20:22:59 | `check_flow_draft` | {"flow_text": "Die Flow-Vorlage unten nutzt einen neuen, toolfreien Agenten `source_evaluator` und eine neue Task `eval… | not needed | yes | {"errors": 0, "warnings": 1, "report": "0 error(s), 1 warning(s):\n- warning (step `assess`): Trial run with the example inputs: loop 'assess' had nothing to go over, so its steps were not tried: is that right for these inputs, or does it go over the wrong list?", "answer": "Die Flow-Vorlage unten nutzt einen neuen, toolfreien Agenten `source_evaluator` und eine neue Task `evaluate_source` (JSON-Bewertung pro Artikel), damit jeder Schritt klein bleibt. Der Review-Schritt zeigt die Tabelle und l… |

Result:

`````json
{
  "errors": 0,
  "warnings": 1,
  "report": "0 error(s), 1 warning(s):\n- warning (step `assess`): Trial run with the example inputs: loop 'assess' had nothing to go over, so its steps were not tried: is that right for these inputs, or does it go over the wrong list?",
  "answer": "Die Flow-Vorlage unten nutzt einen neuen, toolfreien Agenten `source_evaluator` und eine neue Task `evaluate_source` (JSON-Bewertung pro Artikel), damit jeder Schritt klein bleibt. Der Review-Schritt zeigt die Tabelle und lässt Sie die URL-Liste bearbeiten; danach werden die behaltenen URLs in Knowledge aufgenommen (mit Approval, da der Review die Freigabe ist).\n\n````markdown\n---\nname: \"Collect sources\"\ndescription: \"Freely readable, content-rich articles on a topic, checked and added to Knowledge after your selection.\"\nsession_history: false\ninputs:\n  - name: topic\n    type: text\n    label: \"Topic\"\n    description: \"Das Thema der Quellen.\"\n  - name: queries\n    type: list\n    label: \"Queries\"\n    description: \"Suchanfragen, eine pro Zeile.\"\n  - name: folder\n    type: text\n    label: \"Folder\"\n    description: \"Zielordner in knowledge/\"\n    default: \"quellen\"\noutput: add\nsteps:\n  - id: search\n    type: loop\n    over: \"{{ inputs.queries }}\"\n    item_var: query\n    steps:\n      - id: web\n        type: tool\n        tool: websearch\n        inputs:\n          query: \"{{ query }}\"\n          max_results: 8\n  - id: dedupe\n    type: script\n    script: dedupe\n    execution_mode: python\n    inputs:\n      search: \"{{ steps.search }}\"\n  - id: scrape\n    type: loop\n    over: \"{{ steps.dedupe }}\"\n    item_var: item\n    on_error: collect\n    steps:\n      - id: page\n        type: tool\n        tool: scrape_website\n        inputs:\n          url: \"{{ item.url }}\"\n          max_chars: 8000\n  - id: filter\n    type: script\n    script: merge_pages\n    execution_mode: python\n    inputs:\n      items: \"{{ steps.dedupe }}\"\n      scraped: \"{{ steps.scrape }}\"\n  - id: assess\n    type: loop\n    over: \"{{ steps.filter }}\"\n    item_var: page\n    concurrency: 2\n    on_error: collect\n    steps:\n      - id: eval\n        type: agent\n        agent_id: source_evaluator\n        task_id: evaluate_source\n        inputs:\n          topic: \"{{ inputs.topic }}\"\n          text: \"{{ page.text }}\"\n  - id: sources\n    type: script\n    script: join_results\n    execution_mode: python\n    inputs:\n      pages: \"{{ steps.filter }}\"\n      evaluated: \"{{ steps.assess }}\"\n  - id: table\n    type: script\n    script: make_table\n    execution_mode: python\n    inputs:\n      sources: \"{{ steps.sources }}\"\n  - id: review\n    type: hitl\n    message: \"Bitte prüfe die Quellen und lösche, was nicht aufgenommen werden soll (eine URL pro Zeile).\"\n    show: \"{{ steps.table }}\"\n    form:\n      - name: keep\n        type: list\n        label: \"Zu behaltende URLs\"\n        default: \"{{ steps.sources | m
… (13,198 more characters)
`````

### 4. `round_2` · condition · completed · 0.0 s

- Started 2026-11-26 20:23:03, ended 2026-11-26 20:23:03

Inputs:

```json
{
  "condition": false,
  "branch": "else"
}
```

### 5. `review` · condition · completed · 0.0 s

- Started 2026-11-26 20:23:03, ended 2026-11-26 20:23:03

Inputs:

```json
{
  "condition": false,
  "branch": "else"
}
```

### 6. `result` · script · completed · 0.0 s

- Started 2026-11-26 20:23:03, ended 2026-11-26 20:23:03

Inputs:

`````json
{
  "check": {
    "errors": 0,
    "warnings": 1,
    "report": "0 error(s), 1 warning(s):\n- warning (step `assess`): Trial run with the example inputs: loop 'assess' had nothing to go over, so its steps were not tried: is that right for these inputs, or does it go over the wrong list?",
    "answer": "Die Flow-Vorlage unten nutzt einen neuen, toolfreien Agenten `source_evaluator` und eine neue Task `evaluate_source` (JSON-Bewertung pro Artikel), damit jeder Schritt klein bleibt. Der Review-Schritt zeigt die Tabelle und lässt Sie die URL-Liste bearbeiten; danach werden die behaltenen URLs in Knowledge aufgenommen (mit Approval, da der Review die Freigabe ist).\n\n````markdown\n---\nname: \"Collect sources\"\ndescription: \"Freely readable, content-rich articles on a topic, checked and added to Knowledge after your selection.\"\nsession_history: false\ninputs:\n  - name: topic\n    type: text\n    label: \"Topic\"\n    description: \"Das Thema der Quellen.\"\n  - name: queries\n    type: list\n    label: \"Queries\"\n    description: \"Suchanfragen, eine pro Zeile.\"\n  - name: folder\n    type: text\n    label: \"Folder\"\n    description: \"Zielordner in knowledge/\"\n    default: \"quellen\"\noutput: add\nsteps:\n  - id: search\n    type: loop\n    over: \"{{ inputs.queries }}\"\n    item_var: query\n    steps:\n      - id: web\n        type: tool\n        tool: websearch\n        inputs:\n          query: \"{{ query }}\"\n          max_results: 8\n  - id: dedupe\n    type: script\n    script: dedupe\n    execution_mode: python\n    inputs:\n      search: \"{{ steps.search }}\"\n  - id: scrape\n    type: loop\n    over: \"{{ steps.dedupe }}\"\n    item_var: item\n    on_error: collect\n    steps:\n      - id: page\n        type: tool\n        tool: scrape_website\n        inputs:\n          url: \"{{ item.url }}\"\n          max_chars: 8000\n  - id: filter\n    type: script\n    script: merge_pages\n    execution_mode: python\n    inputs:\n      items: \"{{ steps.dedupe }}\"\n      scraped: \"{{ steps.scrape }}\"\n  - id: assess\n    type: loop\n    over: \"{{ steps.filter }}\"\n    item_var: page\n    concurrency: 2\n    on_error: collect\n    steps:\n      - id: eval\n        type: agent\n        agent_id: source_evaluator\n        task_id: evaluate_source\n        inputs:\n          topic: \"{{ inputs.topic }}\"\n          text: \"{{ page.text }}\"\n  - id: sources\n    type: script\n    script: join_results\n    execution_mode: python\n    inputs:\n      pages: \"{{ steps.filter }}\"\n      evaluated: \"{{ steps.assess }}\"\n  - id: table\n    type: script\n    script: make_table\n    execution_mode: python\n    inputs:\n      sources: \"{{ steps.sources }}\"\n  - id: review\n    type: hitl\n    message: \"Bitte prüfe die Quellen und lösche, was nicht aufgenommen werden soll (eine URL pro Zeile).\"\n    show: \"{{ steps.table }}\"\n    form:\n      - name: keep\n        type: list\n        label: \"Zu behaltende URLs\"\n        default: \
… (13,297 more characters)
`````

Result:

`````text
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
5. Loop: Agent bewertet jed
… (6,238 more characters)
`````

## Result

From: `result`

`````text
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

The check finds no errors, 1 hint(s):

```text
0 error(s), 1 warning(s):
- warning (step `assess`): Trial run with the example inputs: loop 'assess' had nothing to go over, so its steps were not tried: is that right for these inputs, or does it go over the wrong list?
```

Trial run with the example inputs: ran for real: websearch × 2, script dedupe, scrape_website × 5, script merge_pages, script join_results, script make_table; samples for: review, add_source; failed and kept as error entries by the loop's on_error: page × 5; loops on their first 2 items (5 where on_error keeps failures).

**Before you save: the design**

What the flow does, step by step:

- `search`: repeats for each item of {{ inputs.queries }}
  - `web`: tool `websearch`, no model
- `dedupe`: script `dedupe`, no model
- `scrape`: repeats for each item of {{ steps.dedupe }}
  - `page`: tool `scrape_website`, no model
- `filter`: script `merge_pages`, no model
- `assess`: repeats for each item of {{ steps.filter }}
  - `eval`: model: agent `source_evaluator` (gemma4:12b, thinking off, no tools), task `evaluate_source`
- `sources`: script `join_results`, no model
- `table`: script `make_table`, no model
- `review`: a person reviews (keep)
- `add`: repeats for each item of {{ steps.review.keep }}
  - `add_source`: tool `knowledge_add`, no model, runs without asking (approve: true)

Check it against these questions:

- A model only where judgment is needed: filtering, comparing dates or numbers, grouping and counting belong in a script step, reading files in a tool step.
- Each agent fits its step: no tools for text work, only the tools it needs otherwise.
- Thinking and the largest model only in the step that judges (reads a whole text, decides who, what, which); small models without thinking for the steps that rephrase or fill in.
- Text the flow writes in a fixed form (a list for a review) is written and read back by scripts, not by agents.
- The loops go over what the request means: 'per customer' is not 'per invoice'.
- Each agent step gets one piece (an item, a group, a short summary), not all the data: prepare in a script, one agent call per item in a loop, join in a script; its card shows how full the context got.
- A loop over data from outside (web pages, mails, files) survives one broken item: on_error: collect, and the steps after it can handle the error entries.
- The values fit: folders, ids, which folder or file a tool reads from or writes to; a review before a change shows what will happen.
- The flow's description says what it really does.
`````

## Not in this record

VAF does not keep these yet, so this record cannot show them:

- which version of the flow, agent, task, skill and script files ran (a file changed later is not seen)
- the exact model behind a name (its digest; a new `ollama pull` may change it)
- what a decision step was asked (the text and the criteria) and with which model
- the system prompt an agent was sent (its agent file and skill summaries as they were then): set RECORD_SYSTEM_PROMPTS=true in the project's .env to keep it
