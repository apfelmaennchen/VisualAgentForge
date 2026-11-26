# Run record: Build a flow

| | |
|---|---|
| Flow | Build a flow (`vaf_build_flow`) |
| Run | `5a93dbde-d617-4dae-b983-6698f1eceeb2` |
| Status | **completed** |
| Started | 2026-11-26 19:55:37 |
| Last change | 2026-11-26 20:04:03 (8 min 25 s) |
| Session | `flow-vaf_build_flow-68722350` |
| Record made | 2026-11-26 20:04:03 |

## Summary

- 6 step(s), 1 agent call(s) with `qwen3.8:27b`
- 2 tool call(s), 0 with an approval decision

## Inputs

```json
{
  "request": "Ein Flow für Zahlungserinnerungen: Aus einer CSV-Datei mit Rechnungen die überfälligen und noch nicht bezahlten finden (Fälligkeit vor heute), mir die Liste zur Prüfung zeigen, und nach meinem OK pro Kunde eine freundliche Zahlungserinnerung entwerfen: eine pro Kunde, mit all seinen offenen Rechnungen darin, nicht eine pro Rechnung. Nur Entwürfe, nichts senden.\n\nDie CSV sieht so aus:\ninvoice,customer,email,amount,due,paid\nR-101,Bäckerei Krume,info@krume.example,240.00,2026-09-15,no",
  "current_flow": "",
  "flow_name": "",
  "example_inputs": "file: invoices.csv",
  "design_review": false
}
```

## Steps

### 1. `blocks` · tool · completed · 0.1 s

- Started 2026-11-26 19:55:37, ended 2026-11-26 19:55:37

Inputs:

```json
{
  "current_flow": ""
}
```

| Time | Tool | Arguments | Approval | Ran | Result |
|---|---|---|---|---|---|
| 2026-11-26 19:55:37 | `flow_building_blocks` | {"current_flow": ""} | not needed | yes | Agents of this project (agent_id): - code_review_agent (model gemma4:12b; 1 tool(s); context 32,768 tokens) - data_extractor (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off) - document_designer (model gemma4:12b; 7 tool(s); context 32,768 tokens) - email_manager (model gemma4:12b; 12 tool(s); context 32,768 tokens) - letter_writer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off) - proofreader (model gemma4:12b; no tools: te… |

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

### 2. `draft` · agent · completed · 8 min 25 s

- Started 2026-11-26 19:55:37, ended 2026-11-26 20:04:02

Inputs:

```json
{
  "request": "Ein Flow für Zahlungserinnerungen: Aus einer CSV-Datei mit Rechnungen die überfälligen und noch nicht bezahlten finden (Fälligkeit vor heute), mir die Liste zur Prüfung zeigen, und nach meinem OK pro Kunde eine freundliche Zahlungserinnerung entwerfen: eine pro Kunde, mit all seinen offenen Rechnungen darin, nicht eine pro Rechnung. Nur Entwürfe, nichts senden.\n\nDie CSV sieht so aus:\ninvoice,customer,email,amount,due,paid\nR-101,Bäckerei Krume,info@krume.example,240.00,2026-09-15,no",
  "current_flow": "",
  "flow_name": "",
  "building_blocks": "Agents of this project (agent_id):\n- code_review_agent (model gemma4:12b; 1 tool(s); context 32,768 tokens)\n- data_extractor (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)\n- document_designer (model gemma4:12b; 7 tool(s); context 32,768 tokens)\n- email_manager (model gemma4:12b; 12 tool(s); context 32,768 tokens)\n- letter_writer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)\n- proofreader (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)\n- tabular_file_agent (model gemma4:12b; 1 tool(s); context 32,768 tokens)\n- tabular_file_sub_agent (model gemma4:12b; 5 tool(s); context 32,768 tokens)\n- text_summarizer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)\n- trip_planner (model gemma4:12b; 5 tool(s); context 32,768 tokens)\n- vaf_default (model gemma4:12b; 29 tool(s); context 32,768 tokens)\n- vaf_image_analyzer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens)\n- vaf_knowledge_analyzer (model gemma4:12b; 8 tool(s); context 32,768 tokens; thinking medium)\n- vaf_max (model gemma4:12b; 1 tool(s); context 32,768 tokens)\n- vaf_session_summarizer (model gemma4:12b; 2 tool(s); context 32,768 tokens)\n- vaf_slim (model gemma4:12b; 8 tool(s); context 32,768 tokens)\n- zeugnis_pruefer (model gemma4:12b; 4 tool(s); context 32,768 tokens)\n- zeugnis_schreiber (model gemma4:12b; 1 tool(s); context 32,768 tokens)\n\nTasks of this project (task_id(variables) -> answer fields):\n- check_destination(home, destination, travel_mode, saturday, sunday) -> {destination, distance_km, highlight, max_temp_c, rain_probability, travel_minutes, weather}: Travel time and weekend weather of one destination, as data a script can rank.\n- classify_message(message) -> {mood, reason, team, urgent}: The same three questions as the decision step of 'Compare decision and agent', answered by a model that writes JSON.\n- combine_summaries(document, focus, summaries) -> text: One overview of a document from the summaries of its parts.\n- day_plan(destination, date, weather, travel, style, wishes) -> text: A one-day plan for a destination, fitted to the weather and the traveller's wishes.\n- draft_reply(email, intent) -> {body, email_id, sender, subject, summary, to}: A reply to one email as data (to, subject, body), not sent; a review step or the user
… (15,185 more characters)
```

- Agent: model `qwen3.8:27b`, agent `vaf_builder`, task `vaf_draft_flow`, 1 model call(s), 15,215 tokens in, 10,495 out, session `flow-vaf_build_flow-68722350`
- Speed: prefill 301 tokens/s (50.5 s), generation 23.1 tokens/s (454.5 s)
- Options: {"num_ctx": 65536}

Instruction (as the agent got it, after the system prompt):

```text
Write a flow for Visual Agent Forge that does what is described below.

<request>
<external_data input="request">
Ein Flow für Zahlungserinnerungen: Aus einer CSV-Datei mit Rechnungen die überfälligen und noch nicht bezahlten finden (Fälligkeit vor heute), mir die Liste zur Prüfung zeigen, und nach meinem OK pro Kunde eine freundliche Zahlungserinnerung entwerfen: eine pro Kunde, mit all seinen offenen Rechnungen darin, nicht eine pro Rechnung. Nur Entwürfe, nichts senden.

Die CSV sieht so aus:
invoice,customer,email,amount,due,paid
R-101,Bäckerei Krume,info@krume.example,240.00,2026-09-15,no
</external_data>
</request>

The person will try the flow on these values; declare its inputs with these names, each written as a name of letters, digits and _ ("EMail Adresse" is `name: email_adresse` with `label: "EMail Adresse"`):

<example_inputs>
<external_data input="example_inputs">
file: invoices.csv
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
- zeugnis_abschnitt(abschnitt, text, endzeugnis, zielnote, austritt, ziel_woerter, hinweise, geschuetzt) -> text: Überarbeitet einen Abschnitt eines Arbeitszeugnisses nach den gewählten Aufträgen (Endzeugnis, Länge, Hinweise), ohne die Bewertung zu ändern. Die Rechtschreibung prüft ein eigener Schritt danach.
- zeugnis_form_pruefen(zeugnis) -> {am_original_pruefen, maengel, unzulaessig, zeugnisart}: Prüft Zeugnisart, Aufbau, Form und unzulässige Inhalte eines Arbeitszeugnisses.
- zeugnis_gliedern(teile) -> {abschnitte}: Ordnet jeden nummerierten Teil eines Arbeitszeugnisses seinem Abschnitt zu (Einleitung, Aufgaben, Leistung …), ohne Text zu schreiben; Grundlage für das abschnittsweise Redigieren.
- zeugnis_saetze_zuordnen(teile) -> {saetze}: Ordnet jeden nummerierten Satz eines Arbeitszeugnisses einem Bereich zu (Gesamtformel, Fachwissen, Verhalten …) oder "ohne Bewertung", ohne Noten und ohne Text zu schreiben; die Prüfung bewertet danach jeden Satz einzeln.
- zeug
… (13,455 more characters)
```

Thinking:

```text
Let me analyze this request. The user wants a flow for payment reminders (Zahlungserinnerungen):

1. Load a CSV file with invoices
2. Find overdue and unpaid invoices (due before today, paid = no)
3. Show the list for review (hitl)
4. After OK, draft a friendly payment reminder per customer: one per customer including all his open invoices, not one per invoice
5. Drafts only, don't send anything

The CSV format:
invoice,customer,email,amount,due,paid
R-101,Bäckerei Krume,info@krume.example,240.00,2026-09-15,no

Example input: `file: invoices.csv` — so the input is `file` of type `file`.

Design:

1. **Input:** `file` (type: file) — the CSV.
2. **Tool step:** `analyze_tabular_file` with `file_path: "{{ inputs.file }}"` — loads the CSV. Result: `{rows: [{'_row': n, invoice: ..., customer: ..., email: ..., amount: ..., due: ..., paid: ...}], total_rows, ...}`
3. **Tool step:** `get_current_datetime()` for today's date. Or a script could compute it, but the datetime tool is fine.
4. **Script step:** filter unpaid (paid == 'no') and due < today, group by customer: per customer → {customer, email, invoices: [{invoice, amount, due}], total}.
5. **hitl step:** show list, form with decision buttons [approve, cancel].
6. **Condition:** decision == 'approve'.
7. **Loop over customers:** agent step per customer drafts a friendly reminder email including all his invoices.
8. **Collect the drafts** — the loop's result is a list.

Now, for the drafting step I need an agent + task. Existing 
… (30,547 more characters)
```

Answer:

`````text
Kurzer Überblick: Der Flow lädt die CSV, filtert per Skript die unbezahlten Rechnungen mit Fälligkeit vor heute und fasst sie **pro Kunde** zusammen, zeigt dir die Liste zur Prüfung und entwirft nach deinem OK eine freundliche Erinnerung pro Kunde (alle offenen Rechnungen darin). Es werden nur Entwürfe erstellt – kein Versand-Schritt ist dabei. Da keine passende Aufgabe existiert, gibt es dazu eine neue Task und einen kleinen Text-Agenten ohne Tools.

````markdown
---
name: Zahlungserinnerungen
description: Findet aus einer Rechnungs-CSV die überfälligen, offenen Rechnungen, zeigt die Liste zur Prüfung und entwirft danach pro Kunde eine freundliche Zahlungserinnerung (eine E-Mail pro Kunde, nichts wird gesendet).
inputs:
  - name: file
    type: file
    label: Rechnungs-CSV
    description: "CSV mit den Spalten invoice, customer, email, amount, due, paid"
output: route
steps:
  - id: read
    type: tool
    tool: analyze_tabular_file
    inputs:
      file_path: "{{ inputs.file }}"
  - id: today
    type: tool
    tool: get_current_datetime
    inputs: {}
  - id: pick
    type: script
    execution_mode: python
    script: overdue_customers
    inputs:
      rows: "{{ steps.read.rows }}"
      today: "{{ steps.today.date }}"
  - id: review
    type: hitl
    message: |
      {% if steps.pick.count == 0 %}
      Keine überfälligen, offenen Rechnungen gefunden – es gibt nichts zu erinnern.
      {% else %}
      **{{ steps.pick.count }}** {{ steps.pick.count == 1 and 'Kunde' or 'Kunden' }} mit überfälligen offenen Rechnungen (Stichtag {{ steps.today.date }}), zusammen **{{ steps.pick.grand_total }}**:

      {% for c in steps.pick.customers %}- **{{ c.customer }}** ({{ c.email }}) – {{ c.invoices | map(attribute='invoice') | join(', ') }} – {{ c.total }}
      {% endfor %}
      Sollen pro Kunde eine freundliche Zahlungserinnerung entworfen werden? Es werden nur Entwürfe erstellt, nichts wird gesendet.
      {% endif %}
    form:
      - name: decision
        type: buttons
        options: [entwerfen, abbrechen]
  - id: route
    type: condition
    condition: "steps.pick.count > 0 and steps.review.decision == 'entwerfen'"
    then:
      - id: drafts
        type: loop
        over: "{{ steps.pick.customers }}"
        item_var: kunde
        concurrency: 2
        on_error: collect
        steps:
          - id: write
            type: agent
            agent_id: reminder_writer
            task_id: draft_payment_reminder
            inputs:
              customer: "{{ kunde.customer }}"
              email: "{{ kunde.email }}"
              invoices: "{{ kunde.invoices }}"
              total: "{{ kunde.total }}"
---
# Zahlungserinnerungen

1. **read / today:** Die CSV wird eingelesen, das heutige Datum abgefragt.
2. **pick:** Ein Skript filtert die unbezahlten Rechnungen mit Fälligkeit vor heute, summiert die Beträge und fasst alles pro Kunde zusammen (Rechnungsnummern, Fälligkeitsdaten, Einzel- und Gesamtsummen).
3. **review:** Du siehst die
… (4,525 more characters)
`````

Result:

`````text
Kurzer Überblick: Der Flow lädt die CSV, filtert per Skript die unbezahlten Rechnungen mit Fälligkeit vor heute und fasst sie **pro Kunde** zusammen, zeigt dir die Liste zur Prüfung und entwirft nach deinem OK eine freundliche Erinnerung pro Kunde (alle offenen Rechnungen darin). Es werden nur Entwürfe erstellt – kein Versand-Schritt ist dabei. Da keine passende Aufgabe existiert, gibt es dazu eine neue Task und einen kleinen Text-Agenten ohne Tools.

````markdown
---
name: Zahlungserinnerungen
description: Findet aus einer Rechnungs-CSV die überfälligen, offenen Rechnungen, zeigt die Liste zur Prüfung und entwirft danach pro Kunde eine freundliche Zahlungserinnerung (eine E-Mail pro Kunde, nichts wird gesendet).
inputs:
  - name: file
    type: file
    label: Rechnungs-CSV
    description: "CSV mit den Spalten invoice, customer, email, amount, due, paid"
output: route
steps:
  - id: read
    type: tool
    tool: analyze_tabular_file
    inputs:
      file_path: "{{ inputs.file }}"
  - id: today
    type: tool
    tool: get_current_datetime
    inputs: {}
  - id: pick
    type: script
    execution_mode: python
    script: overdue_customers
    inputs:
      rows: "{{ steps.read.rows }}"
      today: "{{ steps.today.date }}"
  - id: review
    type: hitl
    message: |
      {% if steps.pick.count == 0 %}
      Keine überfälligen, offenen Rechnungen gefunden – es gibt nichts zu erinnern.
      {% else %}
      **{{ steps.pick.count }}** {{ steps.pick.count == 1 and 'Kunde' or 'Kunden' }} mit überfälligen offenen Rechnungen (Stichtag {{ steps.today.date }}), zusammen **{{ steps.pick.grand_total }}**:

      {% for c in steps.pick.customers %}- **{{ c.customer }}** ({{ c.email }}) – {{ c.invoices | map(attribute='invoice') | join(', ') }} – {{ c.total }}
      {% endfor %}
      Sollen pro Kunde eine freundliche Zahlungserinnerung entworfen werden? Es werden nur Entwürfe erstellt, nichts wird gesendet.
      {% endif %}
    form:
      - name: decision
        type: buttons
        options: [entwerfen, abbrechen]
  - id: route
    type: condition
    condition: "steps.pick.count > 0 and steps.review.decision == 'entwerfen'"
    then:
      - id: drafts
        type: loop
        over: "{{ steps.pick.customers }}"
        item_var: kunde
        concurrency: 2
        on_error: collect
        steps:
          - id: write
            type: agent
            agent_id: reminder_writer
            task_id: draft_payment_reminder
            inputs:
              customer: "{{ kunde.customer }}"
              email: "{{ kunde.email }}"
              invoices: "{{ kunde.invoices }}"
              total: "{{ kunde.total }}"
---
# Zahlungserinnerungen

1. **read / today:** Die CSV wird eingelesen, das heutige Datum abgefragt.
2. **pick:** Ein Skript filtert die unbezahlten Rechnungen mit Fälligkeit vor heute, summiert die Beträge und fasst alles pro Kunde zusammen (Rechnungsnummern, Fälligkeitsdaten, Einzel- und Gesamtsummen).
3. **review:** Du siehst die
… (4,525 more characters)
`````

### 3. `check_1` · tool · completed · 0.3 s

- Started 2026-11-26 20:04:02, ended 2026-11-26 20:04:03

Inputs:

`````json
{
  "flow_text": "Kurzer Überblick: Der Flow lädt die CSV, filtert per Skript die unbezahlten Rechnungen mit Fälligkeit vor heute und fasst sie **pro Kunde** zusammen, zeigt dir die Liste zur Prüfung und entwirft nach deinem OK eine freundliche Erinnerung pro Kunde (alle offenen Rechnungen darin). Es werden nur Entwürfe erstellt – kein Versand-Schritt ist dabei. Da keine passende Aufgabe existiert, gibt es dazu eine neue Task und einen kleinen Text-Agenten ohne Tools.\n\n````markdown\n---\nname: Zahlungserinnerungen\ndescription: Findet aus einer Rechnungs-CSV die überfälligen, offenen Rechnungen, zeigt die Liste zur Prüfung und entwirft danach pro Kunde eine freundliche Zahlungserinnerung (eine E-Mail pro Kunde, nichts wird gesendet).\ninputs:\n  - name: file\n    type: file\n    label: Rechnungs-CSV\n    description: \"CSV mit den Spalten invoice, customer, email, amount, due, paid\"\noutput: route\nsteps:\n  - id: read\n    type: tool\n    tool: analyze_tabular_file\n    inputs:\n      file_path: \"{{ inputs.file }}\"\n  - id: today\n    type: tool\n    tool: get_current_datetime\n    inputs: {}\n  - id: pick\n    type: script\n    execution_mode: python\n    script: overdue_customers\n    inputs:\n      rows: \"{{ steps.read.rows }}\"\n      today: \"{{ steps.today.date }}\"\n  - id: review\n    type: hitl\n    message: |\n      {% if steps.pick.count == 0 %}\n      Keine überfälligen, offenen Rechnungen gefunden – es gibt nichts zu erinnern.\n      {% else %}\n      **{{ steps.pick.count }}** {{ steps.pick.count == 1 and 'Kunde' or 'Kunden' }} mit überfälligen offenen Rechnungen (Stichtag {{ steps.today.date }}), zusammen **{{ steps.pick.grand_total }}**:\n\n      {% for c in steps.pick.customers %}- **{{ c.customer }}** ({{ c.email }}) – {{ c.invoices | map(attribute='invoice') | join(', ') }} – {{ c.total }}\n      {% endfor %}\n      Sollen pro Kunde eine freundliche Zahlungserinnerung entworfen werden? Es werden nur Entwürfe erstellt, nichts wird gesendet.\n      {% endif %}\n    form:\n      - name: decision\n        type: buttons\n        options: [entwerfen, abbrechen]\n  - id: route\n    type: condition\n    condition: \"steps.pick.count > 0 and steps.review.decision == 'entwerfen'\"\n    then:\n      - id: drafts\n        type: loop\n        over: \"{{ steps.pick.customers }}\"\n        item_var: kunde\n        concurrency: 2\n        on_error: collect\n        steps:\n          - id: write\n            type: agent\n            agent_id: reminder_writer\n            task_id: draft_payment_reminder\n            inputs:\n              customer: \"{{ kunde.customer }}\"\n              email: \"{{ kunde.email }}\"\n              invoices: \"{{ kunde.invoices }}\"\n              total: \"{{ kunde.total }}\"\n---\n# Zahlungserinnerungen\n\n1. **read / today:** Die CSV wird eingelesen, das heutige Datum abgefragt.\n2. **pick:** Ein Skript filtert die unbezahlten Rechnungen mit Fälligkeit vor heute, summiert die Beträge und fasst alles pro 
… (4,951 more characters)
`````

| Time | Tool | Arguments | Approval | Ran | Result |
|---|---|---|---|---|---|
| 2026-11-26 20:04:02 | `check_flow_draft` | {"flow_text": "Kurzer Überblick: Der Flow lädt die CSV, filtert per Skript die unbezahlten Rechnungen mit Fälligkeit vo… | not needed | yes | {"errors": 0, "warnings": 0, "report": "No problems found.", "answer": "Kurzer Überblick: Der Flow lädt die CSV, filtert per Skript die unbezahlten Rechnungen mit Fälligkeit vor heute und fasst sie **pro Kunde** zusammen, zeigt dir die Liste zur Prüfung und entwirft nach deinem OK eine freundliche Erinnerung pro Kunde (alle offenen Rechnungen darin). Es werden nur Entwürfe erstellt – kein Versand-Schritt ist dabei. Da keine passende Aufgabe existiert, gibt es dazu eine neue Task und einen klein… |

Result:

`````json
{
  "errors": 0,
  "warnings": 0,
  "report": "No problems found.",
  "answer": "Kurzer Überblick: Der Flow lädt die CSV, filtert per Skript die unbezahlten Rechnungen mit Fälligkeit vor heute und fasst sie **pro Kunde** zusammen, zeigt dir die Liste zur Prüfung und entwirft nach deinem OK eine freundliche Erinnerung pro Kunde (alle offenen Rechnungen darin). Es werden nur Entwürfe erstellt – kein Versand-Schritt ist dabei. Da keine passende Aufgabe existiert, gibt es dazu eine neue Task und einen kleinen Text-Agenten ohne Tools.\n\n````markdown\n---\nname: Zahlungserinnerungen\ndescription: Findet aus einer Rechnungs-CSV die überfälligen, offenen Rechnungen, zeigt die Liste zur Prüfung und entwirft danach pro Kunde eine freundliche Zahlungserinnerung (eine E-Mail pro Kunde, nichts wird gesendet).\ninputs:\n  - name: file\n    type: file\n    label: Rechnungs-CSV\n    description: \"CSV mit den Spalten invoice, customer, email, amount, due, paid\"\noutput: route\nsteps:\n  - id: read\n    type: tool\n    tool: analyze_tabular_file\n    inputs:\n      file_path: \"{{ inputs.file }}\"\n  - id: today\n    type: tool\n    tool: get_current_datetime\n    inputs: {}\n  - id: pick\n    type: script\n    execution_mode: python\n    script: overdue_customers\n    inputs:\n      rows: \"{{ steps.read.rows }}\"\n      today: \"{{ steps.today.date }}\"\n  - id: review\n    type: hitl\n    message: |\n      {% if steps.pick.count == 0 %}\n      Keine überfälligen, offenen Rechnungen gefunden – es gibt nichts zu erinnern.\n      {% else %}\n      **{{ steps.pick.count }}** {{ steps.pick.count == 1 and 'Kunde' or 'Kunden' }} mit überfälligen offenen Rechnungen (Stichtag {{ steps.today.date }}), zusammen **{{ steps.pick.grand_total }}**:\n\n      {% for c in steps.pick.customers %}- **{{ c.customer }}** ({{ c.email }}) – {{ c.invoices | map(attribute='invoice') | join(', ') }} – {{ c.total }}\n      {% endfor %}\n      Sollen pro Kunde eine freundliche Zahlungserinnerung entworfen werden? Es werden nur Entwürfe erstellt, nichts wird gesendet.\n      {% endif %}\n    form:\n      - name: decision\n        type: buttons\n        options: [entwerfen, abbrechen]\n  - id: route\n    type: condition\n    condition: \"steps.pick.count > 0 and steps.review.decision == 'entwerfen'\"\n    then:\n      - id: drafts\n        type: loop\n        over: \"{{ steps.pick.customers }}\"\n        item_var: kunde\n        concurrency: 2\n        on_error: collect\n        steps:\n          - id: write\n            type: agent\n            agent_id: reminder_writer\n            task_id: draft_payment_reminder\n            inputs:\n              customer: \"{{ kunde.customer }}\"\n              email: \"{{ kunde.email }}\"\n              invoices: \"{{ kunde.invoices }}\"\n              total: \"{{ kunde.total }}\"\n---\n# Zahlungserinnerungen\n\n1. **read / today:** Die CSV wird eingelesen, das heutige Datum abgefragt.\n2. **pick:** Ein Skript filtert die unbezahlten Rechnungen mit 
… (13,372 more characters)
`````

### 4. `round_2` · condition · completed · 0.0 s

- Started 2026-11-26 20:04:03, ended 2026-11-26 20:04:03

Inputs:

```json
{
  "condition": false,
  "branch": "else"
}
```

### 5. `review` · condition · completed · 0.0 s

- Started 2026-11-26 20:04:03, ended 2026-11-26 20:04:03

Inputs:

```json
{
  "condition": false,
  "branch": "else"
}
```

### 6. `result` · script · completed · 0.0 s

- Started 2026-11-26 20:04:03, ended 2026-11-26 20:04:03

Inputs:

`````json
{
  "check": {
    "errors": 0,
    "warnings": 0,
    "report": "No problems found.",
    "answer": "Kurzer Überblick: Der Flow lädt die CSV, filtert per Skript die unbezahlten Rechnungen mit Fälligkeit vor heute und fasst sie **pro Kunde** zusammen, zeigt dir die Liste zur Prüfung und entwirft nach deinem OK eine freundliche Erinnerung pro Kunde (alle offenen Rechnungen darin). Es werden nur Entwürfe erstellt – kein Versand-Schritt ist dabei. Da keine passende Aufgabe existiert, gibt es dazu eine neue Task und einen kleinen Text-Agenten ohne Tools.\n\n````markdown\n---\nname: Zahlungserinnerungen\ndescription: Findet aus einer Rechnungs-CSV die überfälligen, offenen Rechnungen, zeigt die Liste zur Prüfung und entwirft danach pro Kunde eine freundliche Zahlungserinnerung (eine E-Mail pro Kunde, nichts wird gesendet).\ninputs:\n  - name: file\n    type: file\n    label: Rechnungs-CSV\n    description: \"CSV mit den Spalten invoice, customer, email, amount, due, paid\"\noutput: route\nsteps:\n  - id: read\n    type: tool\n    tool: analyze_tabular_file\n    inputs:\n      file_path: \"{{ inputs.file }}\"\n  - id: today\n    type: tool\n    tool: get_current_datetime\n    inputs: {}\n  - id: pick\n    type: script\n    execution_mode: python\n    script: overdue_customers\n    inputs:\n      rows: \"{{ steps.read.rows }}\"\n      today: \"{{ steps.today.date }}\"\n  - id: review\n    type: hitl\n    message: |\n      {% if steps.pick.count == 0 %}\n      Keine überfälligen, offenen Rechnungen gefunden – es gibt nichts zu erinnern.\n      {% else %}\n      **{{ steps.pick.count }}** {{ steps.pick.count == 1 and 'Kunde' or 'Kunden' }} mit überfälligen offenen Rechnungen (Stichtag {{ steps.today.date }}), zusammen **{{ steps.pick.grand_total }}**:\n\n      {% for c in steps.pick.customers %}- **{{ c.customer }}** ({{ c.email }}) – {{ c.invoices | map(attribute='invoice') | join(', ') }} – {{ c.total }}\n      {% endfor %}\n      Sollen pro Kunde eine freundliche Zahlungserinnerung entworfen werden? Es werden nur Entwürfe erstellt, nichts wird gesendet.\n      {% endif %}\n    form:\n      - name: decision\n        type: buttons\n        options: [entwerfen, abbrechen]\n  - id: route\n    type: condition\n    condition: \"steps.pick.count > 0 and steps.review.decision == 'entwerfen'\"\n    then:\n      - id: drafts\n        type: loop\n        over: \"{{ steps.pick.customers }}\"\n        item_var: kunde\n        concurrency: 2\n        on_error: collect\n        steps:\n          - id: write\n            type: agent\n            agent_id: reminder_writer\n            task_id: draft_payment_reminder\n            inputs:\n              customer: \"{{ kunde.customer }}\"\n              email: \"{{ kunde.email }}\"\n              invoices: \"{{ kunde.invoices }}\"\n              total: \"{{ kunde.total }}\"\n---\n# Zahlungserinnerungen\n\n1. **read / today:** Die CSV wird eingelesen, das heutige Datum abgefragt.\n2. **pick:** Ein Skript filtert die unbeza
… (13,459 more characters)
`````

Result:

`````text
````markdown
---
name: Zahlungserinnerungen
description: Findet aus einer Rechnungs-CSV die überfälligen, offenen Rechnungen, zeigt die Liste zur Prüfung und entwirft danach pro Kunde eine freundliche Zahlungserinnerung (eine E-Mail pro Kunde, nichts wird gesendet).
inputs:
  - name: file
    type: file
    label: Rechnungs-CSV
    description: "CSV mit den Spalten invoice, customer, email, amount, due, paid"
output: route
steps:
  - id: read
    type: tool
    tool: analyze_tabular_file
    inputs:
      file_path: "{{ inputs.file }}"
  - id: today
    type: tool
    tool: get_current_datetime
    inputs: {}
  - id: pick
    type: script
    execution_mode: python
    script: overdue_customers
    inputs:
      rows: "{{ steps.read.rows }}"
      today: "{{ steps.today.date }}"
  - id: review
    type: hitl
    message: |
      {% if steps.pick.count == 0 %}
      Keine überfälligen, offenen Rechnungen gefunden – es gibt nichts zu erinnern.
      {% else %}
      **{{ steps.pick.count }}** {{ steps.pick.count == 1 and 'Kunde' or 'Kunden' }} mit überfälligen offenen Rechnungen (Stichtag {{ steps.today.date }}), zusammen **{{ steps.pick.grand_total }}**:

      {% for c in steps.pick.customers %}- **{{ c.customer }}** ({{ c.email }}) – {{ c.invoices | map(attribute='invoice') | join(', ') }} – {{ c.total }}
      {% endfor %}
      Sollen pro Kunde eine freundliche Zahlungserinnerung entworfen werden? Es werden nur Entwürfe erstellt, nichts wird gesendet.
      {% endif %}
    form:
      - name: decision
        type: buttons
        options: [entwerfen, abbrechen]
  - id: route
    type: condition
    condition: "steps.pick.count > 0 and steps.review.decision == 'entwerfen'"
    then:
      - id: drafts
        type: loop
        over: "{{ steps.pick.customers }}"
        item_var: kunde
        concurrency: 2
        on_error: collect
        steps:
          - id: write
            type: agent
            agent_id: reminder_writer
            task_id: draft_payment_reminder
            inputs:
              customer: "{{ kunde.customer }}"
              email: "{{ kunde.email }}"
              invoices: "{{ kunde.invoices }}"
              total: "{{ kunde.total }}"
---
# Zahlungserinnerungen

1. **read / today:** Die CSV wird eingelesen, das heutige Datum abgefragt.
2. **pick:** Ein Skript filtert die unbezahlten Rechnungen mit Fälligkeit vor heute, summiert die Beträge und fasst alles pro Kunde zusammen (Rechnungsnummern, Fälligkeitsdaten, Einzel- und Gesamtsummen).
3. **review:** Du siehst die Liste und entscheidest: **entwerfen** oder **abbrechen**.
4. **route → drafts:** Pro Kunde schreibt der Agent genau eine Erinnerung mit all seinen offenen Rechnungen; eine fehlerhafte Erinnerung schlägt nicht den ganzen Durchlauf fehl.

Ergebnis: eine Liste der Entwürfe `{customer, email, subject, body}`. Es wird nichts gesendet.

```python
def overdue_customers(rows, today):
    """Filtert unbezahlte Rechnungen mit Fälligkeit vor heute und fasst sie 
… (5,871 more characters)
`````

## Result

From: `result`

`````text
````markdown
---
name: Zahlungserinnerungen
description: Findet aus einer Rechnungs-CSV die überfälligen, offenen Rechnungen, zeigt die Liste zur Prüfung und entwirft danach pro Kunde eine freundliche Zahlungserinnerung (eine E-Mail pro Kunde, nichts wird gesendet).
inputs:
  - name: file
    type: file
    label: Rechnungs-CSV
    description: "CSV mit den Spalten invoice, customer, email, amount, due, paid"
output: route
steps:
  - id: read
    type: tool
    tool: analyze_tabular_file
    inputs:
      file_path: "{{ inputs.file }}"
  - id: today
    type: tool
    tool: get_current_datetime
    inputs: {}
  - id: pick
    type: script
    execution_mode: python
    script: overdue_customers
    inputs:
      rows: "{{ steps.read.rows }}"
      today: "{{ steps.today.date }}"
  - id: review
    type: hitl
    message: |
      {% if steps.pick.count == 0 %}
      Keine überfälligen, offenen Rechnungen gefunden – es gibt nichts zu erinnern.
      {% else %}
      **{{ steps.pick.count }}** {{ steps.pick.count == 1 and 'Kunde' or 'Kunden' }} mit überfälligen offenen Rechnungen (Stichtag {{ steps.today.date }}), zusammen **{{ steps.pick.grand_total }}**:

      {% for c in steps.pick.customers %}- **{{ c.customer }}** ({{ c.email }}) – {{ c.invoices | map(attribute='invoice') | join(', ') }} – {{ c.total }}
      {% endfor %}
      Sollen pro Kunde eine freundliche Zahlungserinnerung entworfen werden? Es werden nur Entwürfe erstellt, nichts wird gesendet.
      {% endif %}
    form:
      - name: decision
        type: buttons
        options: [entwerfen, abbrechen]
  - id: route
    type: condition
    condition: "steps.pick.count > 0 and steps.review.decision == 'entwerfen'"
    then:
      - id: drafts
        type: loop
        over: "{{ steps.pick.customers }}"
        item_var: kunde
        concurrency: 2
        on_error: collect
        steps:
          - id: write
            type: agent
            agent_id: reminder_writer
            task_id: draft_payment_reminder
            inputs:
              customer: "{{ kunde.customer }}"
              email: "{{ kunde.email }}"
              invoices: "{{ kunde.invoices }}"
              total: "{{ kunde.total }}"
---
# Zahlungserinnerungen

1. **read / today:** Die CSV wird eingelesen, das heutige Datum abgefragt.
2. **pick:** Ein Skript filtert die unbezahlten Rechnungen mit Fälligkeit vor heute, summiert die Beträge und fasst alles pro Kunde zusammen (Rechnungsnummern, Fälligkeitsdaten, Einzel- und Gesamtsummen).
3. **review:** Du siehst die Liste und entscheidest: **entwerfen** oder **abbrechen**.
4. **route → drafts:** Pro Kunde schreibt der Agent genau eine Erinnerung mit all seinen offenen Rechnungen; eine fehlerhafte Erinnerung schlägt nicht den ganzen Durchlauf fehl.

Ergebnis: eine Liste der Entwürfe `{customer, email, subject, body}`. Es wird nichts gesendet.

```python
def overdue_customers(rows, today):
    """Filtert unbezahlte Rechnungen mit Fälligkeit vor heute und fasst sie pro Kunde zusammen."""
    if not isinstance(rows, list):
        raise ValueError(f"rows: Liste mit Zeilen erwartet, bekam {type(rows).__name__}")
    if not isinstance(today, str) or not today:
        raise ValueError(f"today: Datum YYYY-MM-DD erwartet, bekam {today!r}")

    paid_values = ("yes", "true", "1", "ja")
    customers = {}
    order = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError(f"rows: jede Zeile muss ein Objekt sein, bekam {type(row).__name__}")
        if str(row.get("paid", "")).strip().lower() in paid_values:
            continue
        due = str(row.get("due", "")).strip()
        if not due or due >= today:
            continue
        name = str(row.get("customer", "")).strip() or "Unbekannter Kunde"
        if name not in customers:
            customers[name] = {"customer": name, "email": "", "invoices": [], "sum": 0.0, "sum_ok": True}
            order.append(name)
        c = customers[name]
        email = str(row.get("email", "")).strip()
        if email and not c["email"]:
            c["email"] = email
        c["invoices"].append({
            "invoice": str(row.get("invoice", "")).strip(),
            "amount": row.get("amount", ""),
            "due": due,
        })
        try:
            c["sum"] += float(str(row.get("amount", "")).replace(",", ".").replace("€", "").strip())
        except ValueError:
            c["sum_ok"] = False

    result = []
    for name in order:
        c = customers[name]
        c["invoices"].sort(key=lambda inv: inv["due"])
        c["total"] = f"{c['sum']:.2f}" if c["sum_ok"] else ""
        del c["sum"], c["sum_ok"]
        result.append(c)

    grand = 0.0
    for c in result:
        try:
            grand += float(c["total"])
        except ValueError:
            pass
    return {
        "customers": result,
        "count": len(result),
        "grand_total": f"{grand:.2f}" if result else "",
    }
```
````

````markdown
---
name: draft_payment_reminder
description: Entwirft eine freundliche Zahlungserinnerung an einen Kunden mit all seinen offenen Rechnungen (nur Entwurf, wird nicht gesendet).
input_variables:
  - customer
  - email
  - invoices
  - total
output_format: json
output_schema:
  type: object
  properties:
    customer:
      type: string
      description: "Name des Kunden, wie in der Aufgabe"
    email:
      type: string
      description: "E-Mail-Adresse des Kunden, wie in der Aufgabe"
    subject:
      type: string
      description: "Kurze Betreffzeile für die Erinnerung"
    body:
      type: string
      description: "Vollständiger Text der Zahlungserinnerung"
  required: [customer, email, subject, body]
---
Entwirf eine freundliche, höfliche Zahlungserinnerung auf Deutsch an den Kunden {{ customer }} ({{ email }}).

Die offenen Rechnungen dieses Kunden sind:
{{ invoices }}

Die offene Gesamtsumme beträgt {{ total }}.

Anforderungen an den Text:
- Nenne jede offene Rechnung mit Nummer, Fälligkeitsdatum und Betrag.
- Halte den Ton freundlich und verständnisvoll: keine Drohungen, keine Fristen, keine Zinsen oder Mahngebühren.
- Erinnere daran, dass die Zahlung vielleicht schon unterwegs ist, und bitte um eine kurze Rückmeldung, falls etwas nicht stimmt.
- Bleibe unter 150 Wörtern.

Erfinde keine Rechnungen, Beträge oder Daten, die nicht in der Liste stehen. Gib das Ergebnis als JSON mit den Feldern customer, email, subject und body zurück.
````

````markdown
---
name: reminder_writer
model: "default"
max_tool_turns: 0
tools: []
options:
  num_ctx: default
  think: false
---
Du schreibst freundliche, professionelle E-Mails auf Deutsch, etwa Zahlungserinnerungen.

Regeln:
- Nimm nur Beträge, Rechnungsnummern und Daten auf, die die Aufgabe angibt; erfinde nichts hinzu.
- Ton: freundlich und verständnisvoll, ohne Drohungen, Fristen, Zinsen oder Mahngebühren.
- Antworte exakt im Format, das die Aufgabe verlangt (z. B. nur das JSON-Objekt), ohne Kommentare.
````

The check finds no problems.

Trial run with the example inputs: ran for real: analyze_tabular_file, get_current_datetime, script overdue_customers; samples for: review, write × 2.

**Before you save: the design**

What the flow does, step by step:

- `read`: tool `analyze_tabular_file`, no model
- `today`: tool `get_current_datetime`, no model
- `pick`: script `overdue_customers`, no model
- `review`: a person reviews (decision)
- `route`: if steps.pick.count > 0 and steps.review.decision == 'entwerfen'
  then:
    - `drafts`: repeats for each item of {{ steps.pick.customers }}
      - `write`: model: agent `reminder_writer` (gemma4:12b, thinking off, no tools), task `draft_payment_reminder`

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
