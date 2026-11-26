# Run record: Build a flow

| | |
|---|---|
| Flow | Build a flow (`vaf_build_flow`) |
| Run | `4dff79cc-b7bf-4e7f-9445-f1e6df1019b4` |
| Status | **completed** |
| Started | 2026-11-26 20:23:03 |
| Last change | 2026-11-26 20:30:23 (7 min 20 s) |
| Session | `flow-vaf_build_flow-f1ebc011` |
| Record made | 2026-11-26 20:30:23 |

## Summary

- 6 step(s), 1 agent call(s) with `inkling-2-mini`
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

- Started 2026-11-26 20:23:03, ended 2026-11-26 20:23:03

Inputs:

```json
{
  "current_flow": ""
}
```

| Time | Tool | Arguments | Approval | Ran | Result |
|---|---|---|---|---|---|
| 2026-11-26 20:23:03 | `flow_building_blocks` | {"current_flow": ""} | not needed | yes | Agents of this project (agent_id): - code_review_agent (model gemma4:12b; 1 tool(s); context 32,768 tokens) - data_extractor (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off) - document_designer (model gemma4:12b; 7 tool(s); context 32,768 tokens) - email_manager (model gemma4:12b; 12 tool(s); context 32,768 tokens) - letter_writer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off) - proofreader (model gemma4:12b; no tools: te… |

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

### 2. `draft` · agent · completed · 7 min 19 s

- Started 2026-11-26 20:23:03, ended 2026-11-26 20:30:23

Inputs:

```json
{
  "request": "Ein Flow für Zahlungserinnerungen: Aus einer CSV-Datei mit Rechnungen die überfälligen und noch nicht bezahlten finden (Fälligkeit vor heute), mir die Liste zur Prüfung zeigen, und nach meinem OK pro Kunde eine freundliche Zahlungserinnerung entwerfen: eine pro Kunde, mit all seinen offenen Rechnungen darin, nicht eine pro Rechnung. Nur Entwürfe, nichts senden.\n\nDie CSV sieht so aus:\ninvoice,customer,email,amount,due,paid\nR-101,Bäckerei Krume,info@krume.example,240.00,2026-09-15,no",
  "current_flow": "",
  "flow_name": "",
  "building_blocks": "Agents of this project (agent_id):\n- code_review_agent (model gemma4:12b; 1 tool(s); context 32,768 tokens)\n- data_extractor (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)\n- document_designer (model gemma4:12b; 7 tool(s); context 32,768 tokens)\n- email_manager (model gemma4:12b; 12 tool(s); context 32,768 tokens)\n- letter_writer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)\n- proofreader (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)\n- tabular_file_agent (model gemma4:12b; 1 tool(s); context 32,768 tokens)\n- tabular_file_sub_agent (model gemma4:12b; 5 tool(s); context 32,768 tokens)\n- text_summarizer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)\n- trip_planner (model gemma4:12b; 5 tool(s); context 32,768 tokens)\n- vaf_default (model gemma4:12b; 29 tool(s); context 32,768 tokens)\n- vaf_image_analyzer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens)\n- vaf_knowledge_analyzer (model gemma4:12b; 8 tool(s); context 32,768 tokens; thinking medium)\n- vaf_max (model gemma4:12b; 1 tool(s); context 32,768 tokens)\n- vaf_session_summarizer (model gemma4:12b; 2 tool(s); context 32,768 tokens)\n- vaf_slim (model gemma4:12b; 8 tool(s); context 32,768 tokens)\n- zeugnis_pruefer (model gemma4:12b; 4 tool(s); context 32,768 tokens)\n- zeugnis_schreiber (model gemma4:12b; 1 tool(s); context 32,768 tokens)\n\nTasks of this project (task_id(variables) -> answer fields):\n- check_destination(home, destination, travel_mode, saturday, sunday) -> {destination, distance_km, highlight, max_temp_c, rain_probability, travel_minutes, weather}: Travel time and weekend weather of one destination, as data a script can rank.\n- classify_message(message) -> {mood, reason, team, urgent}: The same three questions as the decision step of 'Compare decision and agent', answered by a model that writes JSON.\n- combine_summaries(document, focus, summaries) -> text: One overview of a document from the summaries of its parts.\n- day_plan(destination, date, weather, travel, style, wishes) -> text: A one-day plan for a destination, fitted to the weather and the traveller's wishes.\n- draft_reply(email, intent) -> {body, email_id, sender, subject, summary, to}: A reply to one email as data (to, subject, body), not sent; a review step or the user
… (15,185 more characters)
```

- Agent: model `inkling-2-mini`, agent `vaf_builder`, task `vaf_draft_flow`, 1 model call(s), 16,927 tokens in, 9,970 out, session `flow-vaf_build_flow-f1ebc011`
- Speed: prefill 365 tokens/s (46.3 s), generation 25.4 tokens/s (393.1 s)
- Options: {"num_ctx": 65536, "think": "medium", "temperature": 1.0, "top_p": 1.0, "top_k": 0}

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
Let me design the flow.

Inputs: `file: invoices.csv` — a file input. The example inputs only give `file`. The task says declare inputs with names given... example inputs: "file: invoices.csv". So one input named `file` of type file.

Steps:
1. Tool step: analyze_tabular_file(file_path: "{{ inputs.file }}") → rows with invoice, customer, email, amount, due, paid.
2. Script step: filter overdue and unpaid (due < today). Need current date — get_current_datetime tool step. Or script can use datetime.date.today(). Inline script in a flow can use Python — likely yes, sandboxed. The flow authoring skill says arithmetic and reshaping in script steps. A script can compute today's date with datetime. Safer to call get_current_datetime tool? A script with `from datetime import date` should work. I'll use a script with datetime.date.today().

Actually to be safe, could do both: script step `filter_overdue(rows)` that compares due < date.today() and paid != 'yes' (case-insensitive). Group by customer.

3. Hitl step: show the list for review (message with the list, form to confirm?). The requirement: "mir die Liste zur Prüfung zeigen, und nach meinem OK pro Kunde eine freundliche Zahlungserinnerung entwerfen". So review step per customer? "nach meinem OK pro Kunde" — after my OK per customer. So a hitl step with a list of customers, then an agent step per customer that drafts a reminder.

Design: script produces grouped dict: customer → {email, invoices: [{invoice, amount, due}], total}. 
… (25,727 more characters)
```

Answer:

`````text
Ich habe einen Flow gebaut, der die CSV liest, offene/überfällige Rechnungen pro Kunde bündelt, eine Prüfung mit Buttons zeigt und danach pro Kunde genau eine freundliche Erinnerung entwirft (nur Entwürfe, nichts wird versendet). Neuer Agent `reminder_writer` (keine Tools, ohne Denken) und neue Task `draft_reminder` (JSON: subject + body) kommen jeweils im eigenen Block.

````markdown
---
name: invoice_reminders
description: Finds overdue unpaid invoices in a CSV, shows them for review and drafts one friendly payment reminder per customer (only drafts, nothing sent).
inputs:
  - name: file
    type: file
    label: CSV-Datei mit Rechnungen
    description: CSV mit den Spalten invoice, customer, email, amount, due, paid
output: draft_if_ok
steps:
  - id: read
    type: tool
    tool: analyze_tabular_file
    inputs:
      file_path: "{{ inputs.file }}"
  - id: groups
    type: script
    script: filter_group
    execution_mode: python
    inputs:
      rows: "{{ steps.read.rows }}"
  - id: review
    type: hitl
    message: "Es wurden überfällige, unbezahlte Rechnungen gefunden (siehe unten). Bitte prüfen: Nach „ok“ wird pro Kunde eine freundliche Zahlungserinnerung entworfen — nur Entwürfe, nichts wird versendet."
    show: "{{ steps.groups.report_text }}"
    form:
      - name: decision
        type: buttons
        options: [ok, cancel]
  - id: draft_if_ok
    type: condition
    condition: "steps.review.decision == 'ok'"
    then:
      - id: per_customer
        type: loop
        over: "{{ steps.groups.customers }}"
        item_var: customer
        concurrency: 2
        steps:
          - id: draft
            type: agent
            agent_id: reminder_writer
            task_id: draft_reminder
            inputs:
              customer_name: "{{ customer.name }}"
              customer_email: "{{ customer.email }}"
              invoice_text: "{{ customer.invoice_text }}"
              total: "{{ customer.total_text }}"
---
# Zahlungserinnerungen

1. Liest die CSV (`invoice, customer, email, amount, due, paid`).
2. Filtert unbezahlte Rechnungen mit Fälligkeit vor heute, gruppiert sie pro Kunde (inkl. Gesamtsumme) und baut eine Prüf-Liste.
3. Zeigt die Liste in einer Prüfung; der Mensch entscheidet pro Lauf: `ok` = Entwürfe anlegen, `cancel` = nichts tun.
4. Nach `ok` entwirft pro Kunde eine freundliche Zahlungserinnerung (eine pro Kunde, alle offenen Rechnungen im Text, nicht eine pro Rechnung). Ergebnis: Liste der Entwürfe. Nichts wird gesendet.

```python
def filter_group(rows):
    from datetime import date, datetime

    today = date.today().isoformat()
    groups = {}
    skipped = 0
    for r in rows:
        due = (r.get("due") or "").strip()
        paid = (r.get("paid") or "").strip().lower()
        name = (r.get("customer") or "").strip()
        email = (r.get("email") or "").strip()
        inv = (r.get("invoice") or "").strip()
        amount_s = (r.get("amount") or "").strip().replace(",", ".")
        if paid in ("yes", 
… (3,295 more characters)
`````

Result:

`````text
Ich habe einen Flow gebaut, der die CSV liest, offene/überfällige Rechnungen pro Kunde bündelt, eine Prüfung mit Buttons zeigt und danach pro Kunde genau eine freundliche Erinnerung entwirft (nur Entwürfe, nichts wird versendet). Neuer Agent `reminder_writer` (keine Tools, ohne Denken) und neue Task `draft_reminder` (JSON: subject + body) kommen jeweils im eigenen Block.

````markdown
---
name: invoice_reminders
description: Finds overdue unpaid invoices in a CSV, shows them for review and drafts one friendly payment reminder per customer (only drafts, nothing sent).
inputs:
  - name: file
    type: file
    label: CSV-Datei mit Rechnungen
    description: CSV mit den Spalten invoice, customer, email, amount, due, paid
output: draft_if_ok
steps:
  - id: read
    type: tool
    tool: analyze_tabular_file
    inputs:
      file_path: "{{ inputs.file }}"
  - id: groups
    type: script
    script: filter_group
    execution_mode: python
    inputs:
      rows: "{{ steps.read.rows }}"
  - id: review
    type: hitl
    message: "Es wurden überfällige, unbezahlte Rechnungen gefunden (siehe unten). Bitte prüfen: Nach „ok“ wird pro Kunde eine freundliche Zahlungserinnerung entworfen — nur Entwürfe, nichts wird versendet."
    show: "{{ steps.groups.report_text }}"
    form:
      - name: decision
        type: buttons
        options: [ok, cancel]
  - id: draft_if_ok
    type: condition
    condition: "steps.review.decision == 'ok'"
    then:
      - id: per_customer
        type: loop
        over: "{{ steps.groups.customers }}"
        item_var: customer
        concurrency: 2
        steps:
          - id: draft
            type: agent
            agent_id: reminder_writer
            task_id: draft_reminder
            inputs:
              customer_name: "{{ customer.name }}"
              customer_email: "{{ customer.email }}"
              invoice_text: "{{ customer.invoice_text }}"
              total: "{{ customer.total_text }}"
---
# Zahlungserinnerungen

1. Liest die CSV (`invoice, customer, email, amount, due, paid`).
2. Filtert unbezahlte Rechnungen mit Fälligkeit vor heute, gruppiert sie pro Kunde (inkl. Gesamtsumme) und baut eine Prüf-Liste.
3. Zeigt die Liste in einer Prüfung; der Mensch entscheidet pro Lauf: `ok` = Entwürfe anlegen, `cancel` = nichts tun.
4. Nach `ok` entwirft pro Kunde eine freundliche Zahlungserinnerung (eine pro Kunde, alle offenen Rechnungen im Text, nicht eine pro Rechnung). Ergebnis: Liste der Entwürfe. Nichts wird gesendet.

```python
def filter_group(rows):
    from datetime import date, datetime

    today = date.today().isoformat()
    groups = {}
    skipped = 0
    for r in rows:
        due = (r.get("due") or "").strip()
        paid = (r.get("paid") or "").strip().lower()
        name = (r.get("customer") or "").strip()
        email = (r.get("email") or "").strip()
        inv = (r.get("invoice") or "").strip()
        amount_s = (r.get("amount") or "").strip().replace(",", ".")
        if paid in ("yes", 
… (3,295 more characters)
`````

### 3. `check_1` · tool · completed · 0.2 s

- Started 2026-11-26 20:30:23, ended 2026-11-26 20:30:23

Inputs:

`````json
{
  "flow_text": "Ich habe einen Flow gebaut, der die CSV liest, offene/überfällige Rechnungen pro Kunde bündelt, eine Prüfung mit Buttons zeigt und danach pro Kunde genau eine freundliche Erinnerung entwirft (nur Entwürfe, nichts wird versendet). Neuer Agent `reminder_writer` (keine Tools, ohne Denken) und neue Task `draft_reminder` (JSON: subject + body) kommen jeweils im eigenen Block.\n\n````markdown\n---\nname: invoice_reminders\ndescription: Finds overdue unpaid invoices in a CSV, shows them for review and drafts one friendly payment reminder per customer (only drafts, nothing sent).\ninputs:\n  - name: file\n    type: file\n    label: CSV-Datei mit Rechnungen\n    description: CSV mit den Spalten invoice, customer, email, amount, due, paid\noutput: draft_if_ok\nsteps:\n  - id: read\n    type: tool\n    tool: analyze_tabular_file\n    inputs:\n      file_path: \"{{ inputs.file }}\"\n  - id: groups\n    type: script\n    script: filter_group\n    execution_mode: python\n    inputs:\n      rows: \"{{ steps.read.rows }}\"\n  - id: review\n    type: hitl\n    message: \"Es wurden überfällige, unbezahlte Rechnungen gefunden (siehe unten). Bitte prüfen: Nach „ok“ wird pro Kunde eine freundliche Zahlungserinnerung entworfen — nur Entwürfe, nichts wird versendet.\"\n    show: \"{{ steps.groups.report_text }}\"\n    form:\n      - name: decision\n        type: buttons\n        options: [ok, cancel]\n  - id: draft_if_ok\n    type: condition\n    condition: \"steps.review.decision == 'ok'\"\n    then:\n      - id: per_customer\n        type: loop\n        over: \"{{ steps.groups.customers }}\"\n        item_var: customer\n        concurrency: 2\n        steps:\n          - id: draft\n            type: agent\n            agent_id: reminder_writer\n            task_id: draft_reminder\n            inputs:\n              customer_name: \"{{ customer.name }}\"\n              customer_email: \"{{ customer.email }}\"\n              invoice_text: \"{{ customer.invoice_text }}\"\n              total: \"{{ customer.total_text }}\"\n---\n# Zahlungserinnerungen\n\n1. Liest die CSV (`invoice, customer, email, amount, due, paid`).\n2. Filtert unbezahlte Rechnungen mit Fälligkeit vor heute, gruppiert sie pro Kunde (inkl. Gesamtsumme) und baut eine Prüf-Liste.\n3. Zeigt die Liste in einer Prüfung; der Mensch entscheidet pro Lauf: `ok` = Entwürfe anlegen, `cancel` = nichts tun.\n4. Nach `ok` entwirft pro Kunde eine freundliche Zahlungserinnerung (eine pro Kunde, alle offenen Rechnungen im Text, nicht eine pro Rechnung). Ergebnis: Liste der Entwürfe. Nichts wird gesendet.\n\n```python\ndef filter_group(rows):\n    from datetime import date, datetime\n\n    today = date.today().isoformat()\n    groups = {}\n    skipped = 0\n    for r in rows:\n        due = (r.get(\"due\") or \"\").strip()\n        paid = (r.get(\"paid\") or \"\").strip().lower()\n        name = (r.get(\"customer\") or \"\").strip()\n        email = (r.get(\"email\") or \"\").strip()\n        inv = (r.g
… (3,701 more characters)
`````

| Time | Tool | Arguments | Approval | Ran | Result |
|---|---|---|---|---|---|
| 2026-11-26 20:30:23 | `check_flow_draft` | {"flow_text": "Ich habe einen Flow gebaut, der die CSV liest, offene/überfällige Rechnungen pro Kunde bündelt, eine Prü… | not needed | yes | {"errors": 0, "warnings": 0, "report": "No problems found.", "answer": "Ich habe einen Flow gebaut, der die CSV liest, offene/überfällige Rechnungen pro Kunde bündelt, eine Prüfung mit Buttons zeigt und danach pro Kunde genau eine freundliche Erinnerung entwirft (nur Entwürfe, nichts wird versendet). Neuer Agent `reminder_writer` (keine Tools, ohne Denken) und neue Task `draft_reminder` (JSON: subject + body) kommen jeweils im eigenen Block.\n\n````markdown\n---\nname: invoice_reminders\ndescri… |

Result:

`````json
{
  "errors": 0,
  "warnings": 0,
  "report": "No problems found.",
  "answer": "Ich habe einen Flow gebaut, der die CSV liest, offene/überfällige Rechnungen pro Kunde bündelt, eine Prüfung mit Buttons zeigt und danach pro Kunde genau eine freundliche Erinnerung entwirft (nur Entwürfe, nichts wird versendet). Neuer Agent `reminder_writer` (keine Tools, ohne Denken) und neue Task `draft_reminder` (JSON: subject + body) kommen jeweils im eigenen Block.\n\n````markdown\n---\nname: invoice_reminders\ndescription: Finds overdue unpaid invoices in a CSV, shows them for review and drafts one friendly payment reminder per customer (only drafts, nothing sent).\ninputs:\n  - name: file\n    type: file\n    label: CSV-Datei mit Rechnungen\n    description: CSV mit den Spalten invoice, customer, email, amount, due, paid\noutput: draft_if_ok\nsteps:\n  - id: read\n    type: tool\n    tool: analyze_tabular_file\n    inputs:\n      file_path: \"{{ inputs.file }}\"\n  - id: groups\n    type: script\n    script: filter_group\n    execution_mode: python\n    inputs:\n      rows: \"{{ steps.read.rows }}\"\n  - id: review\n    type: hitl\n    message: \"Es wurden überfällige, unbezahlte Rechnungen gefunden (siehe unten). Bitte prüfen: Nach „ok“ wird pro Kunde eine freundliche Zahlungserinnerung entworfen — nur Entwürfe, nichts wird versendet.\"\n    show: \"{{ steps.groups.report_text }}\"\n    form:\n      - name: decision\n        type: buttons\n        options: [ok, cancel]\n  - id: draft_if_ok\n    type: condition\n    condition: \"steps.review.decision == 'ok'\"\n    then:\n      - id: per_customer\n        type: loop\n        over: \"{{ steps.groups.customers }}\"\n        item_var: customer\n        concurrency: 2\n        steps:\n          - id: draft\n            type: agent\n            agent_id: reminder_writer\n            task_id: draft_reminder\n            inputs:\n              customer_name: \"{{ customer.name }}\"\n              customer_email: \"{{ customer.email }}\"\n              invoice_text: \"{{ customer.invoice_text }}\"\n              total: \"{{ customer.total_text }}\"\n---\n# Zahlungserinnerungen\n\n1. Liest die CSV (`invoice, customer, email, amount, due, paid`).\n2. Filtert unbezahlte Rechnungen mit Fälligkeit vor heute, gruppiert sie pro Kunde (inkl. Gesamtsumme) und baut eine Prüf-Liste.\n3. Zeigt die Liste in einer Prüfung; der Mensch entscheidet pro Lauf: `ok` = Entwürfe anlegen, `cancel` = nichts tun.\n4. Nach `ok` entwirft pro Kunde eine freundliche Zahlungserinnerung (eine pro Kunde, alle offenen Rechnungen im Text, nicht eine pro Rechnung). Ergebnis: Liste der Entwürfe. Nichts wird gesendet.\n\n```python\ndef filter_group(rows):\n    from datetime import date, datetime\n\n    today = date.today().isoformat()\n    groups = {}\n    skipped = 0\n    for r in rows:\n        due = (r.get(\"due\") or \"\").strip()\n        paid = (r.get(\"paid\") or \"\").strip().lower()\n        name = (r.get(\"customer\") or \"\").strip()\n       
… (10,744 more characters)
`````

### 4. `round_2` · condition · completed · 0.0 s

- Started 2026-11-26 20:30:23, ended 2026-11-26 20:30:23

Inputs:

```json
{
  "condition": false,
  "branch": "else"
}
```

### 5. `review` · condition · completed · 0.0 s

- Started 2026-11-26 20:30:23, ended 2026-11-26 20:30:23

Inputs:

```json
{
  "condition": false,
  "branch": "else"
}
```

### 6. `result` · script · completed · 0.0 s

- Started 2026-11-26 20:30:23, ended 2026-11-26 20:30:23

Inputs:

`````json
{
  "check": {
    "errors": 0,
    "warnings": 0,
    "report": "No problems found.",
    "answer": "Ich habe einen Flow gebaut, der die CSV liest, offene/überfällige Rechnungen pro Kunde bündelt, eine Prüfung mit Buttons zeigt und danach pro Kunde genau eine freundliche Erinnerung entwirft (nur Entwürfe, nichts wird versendet). Neuer Agent `reminder_writer` (keine Tools, ohne Denken) und neue Task `draft_reminder` (JSON: subject + body) kommen jeweils im eigenen Block.\n\n````markdown\n---\nname: invoice_reminders\ndescription: Finds overdue unpaid invoices in a CSV, shows them for review and drafts one friendly payment reminder per customer (only drafts, nothing sent).\ninputs:\n  - name: file\n    type: file\n    label: CSV-Datei mit Rechnungen\n    description: CSV mit den Spalten invoice, customer, email, amount, due, paid\noutput: draft_if_ok\nsteps:\n  - id: read\n    type: tool\n    tool: analyze_tabular_file\n    inputs:\n      file_path: \"{{ inputs.file }}\"\n  - id: groups\n    type: script\n    script: filter_group\n    execution_mode: python\n    inputs:\n      rows: \"{{ steps.read.rows }}\"\n  - id: review\n    type: hitl\n    message: \"Es wurden überfällige, unbezahlte Rechnungen gefunden (siehe unten). Bitte prüfen: Nach „ok“ wird pro Kunde eine freundliche Zahlungserinnerung entworfen — nur Entwürfe, nichts wird versendet.\"\n    show: \"{{ steps.groups.report_text }}\"\n    form:\n      - name: decision\n        type: buttons\n        options: [ok, cancel]\n  - id: draft_if_ok\n    type: condition\n    condition: \"steps.review.decision == 'ok'\"\n    then:\n      - id: per_customer\n        type: loop\n        over: \"{{ steps.groups.customers }}\"\n        item_var: customer\n        concurrency: 2\n        steps:\n          - id: draft\n            type: agent\n            agent_id: reminder_writer\n            task_id: draft_reminder\n            inputs:\n              customer_name: \"{{ customer.name }}\"\n              customer_email: \"{{ customer.email }}\"\n              invoice_text: \"{{ customer.invoice_text }}\"\n              total: \"{{ customer.total_text }}\"\n---\n# Zahlungserinnerungen\n\n1. Liest die CSV (`invoice, customer, email, amount, due, paid`).\n2. Filtert unbezahlte Rechnungen mit Fälligkeit vor heute, gruppiert sie pro Kunde (inkl. Gesamtsumme) und baut eine Prüf-Liste.\n3. Zeigt die Liste in einer Prüfung; der Mensch entscheidet pro Lauf: `ok` = Entwürfe anlegen, `cancel` = nichts tun.\n4. Nach `ok` entwirft pro Kunde eine freundliche Zahlungserinnerung (eine pro Kunde, alle offenen Rechnungen im Text, nicht eine pro Rechnung). Ergebnis: Liste der Entwürfe. Nichts wird gesendet.\n\n```python\ndef filter_group(rows):\n    from datetime import date, datetime\n\n    today = date.today().isoformat()\n    groups = {}\n    skipped = 0\n    for r in rows:\n        due = (r.get(\"due\") or \"\").strip()\n        paid = (r.get(\"paid\") or \"\").strip().lower()\n        name = (r.get(\"customer\") or \
… (10,827 more characters)
`````

Result:

`````text
````markdown
---
name: invoice_reminders
description: Finds overdue unpaid invoices in a CSV, shows them for review and drafts one friendly payment reminder per customer (only drafts, nothing sent).
inputs:
  - name: file
    type: file
    label: CSV-Datei mit Rechnungen
    description: CSV mit den Spalten invoice, customer, email, amount, due, paid
output: draft_if_ok
steps:
  - id: read
    type: tool
    tool: analyze_tabular_file
    inputs:
      file_path: "{{ inputs.file }}"
  - id: groups
    type: script
    script: filter_group
    execution_mode: python
    inputs:
      rows: "{{ steps.read.rows }}"
  - id: review
    type: hitl
    message: "Es wurden überfällige, unbezahlte Rechnungen gefunden (siehe unten). Bitte prüfen: Nach „ok“ wird pro Kunde eine freundliche Zahlungserinnerung entworfen — nur Entwürfe, nichts wird versendet."
    show: "{{ steps.groups.report_text }}"
    form:
      - name: decision
        type: buttons
        options: [ok, cancel]
  - id: draft_if_ok
    type: condition
    condition: "steps.review.decision == 'ok'"
    then:
      - id: per_customer
        type: loop
        over: "{{ steps.groups.customers }}"
        item_var: customer
        concurrency: 2
        steps:
          - id: draft
            type: agent
            agent_id: reminder_writer
            task_id: draft_reminder
            inputs:
              customer_name: "{{ customer.name }}"
              customer_email: "{{ customer.email }}"
              invoice_text: "{{ customer.invoice_text }}"
              total: "{{ customer.total_text }}"
---
# Zahlungserinnerungen

1. Liest die CSV (`invoice, customer, email, amount, due, paid`).
2. Filtert unbezahlte Rechnungen mit Fälligkeit vor heute, gruppiert sie pro Kunde (inkl. Gesamtsumme) und baut eine Prüf-Liste.
3. Zeigt die Liste in einer Prüfung; der Mensch entscheidet pro Lauf: `ok` = Entwürfe anlegen, `cancel` = nichts tun.
4. Nach `ok` entwirft pro Kunde eine freundliche Zahlungserinnerung (eine pro Kunde, alle offenen Rechnungen im Text, nicht eine pro Rechnung). Ergebnis: Liste der Entwürfe. Nichts wird gesendet.

```python
def filter_group(rows):
    from datetime import date, datetime

    today = date.today().isoformat()
    groups = {}
    skipped = 0
    for r in rows:
        due = (r.get("due") or "").strip()
        paid = (r.get("paid") or "").strip().lower()
        name = (r.get("customer") or "").strip()
        email = (r.get("email") or "").strip()
        inv = (r.get("invoice") or "").strip()
        amount_s = (r.get("amount") or "").strip().replace(",", ".")
        if paid in ("yes", "y", "true", "1", "paid", "bezahlt"):
            continue
        if not name or not due:
            skipped += 1
            continue
        try:
            datetime.strptime(due, "%Y-%m-%d")
        except ValueError:
            skipped += 1
            continue
        if due >= today:
            continue
        try:
            amount = float(amount_s)
        e
… (4,716 more characters)
`````

## Result

From: `result`

`````text
````markdown
---
name: invoice_reminders
description: Finds overdue unpaid invoices in a CSV, shows them for review and drafts one friendly payment reminder per customer (only drafts, nothing sent).
inputs:
  - name: file
    type: file
    label: CSV-Datei mit Rechnungen
    description: CSV mit den Spalten invoice, customer, email, amount, due, paid
output: draft_if_ok
steps:
  - id: read
    type: tool
    tool: analyze_tabular_file
    inputs:
      file_path: "{{ inputs.file }}"
  - id: groups
    type: script
    script: filter_group
    execution_mode: python
    inputs:
      rows: "{{ steps.read.rows }}"
  - id: review
    type: hitl
    message: "Es wurden überfällige, unbezahlte Rechnungen gefunden (siehe unten). Bitte prüfen: Nach „ok“ wird pro Kunde eine freundliche Zahlungserinnerung entworfen — nur Entwürfe, nichts wird versendet."
    show: "{{ steps.groups.report_text }}"
    form:
      - name: decision
        type: buttons
        options: [ok, cancel]
  - id: draft_if_ok
    type: condition
    condition: "steps.review.decision == 'ok'"
    then:
      - id: per_customer
        type: loop
        over: "{{ steps.groups.customers }}"
        item_var: customer
        concurrency: 2
        steps:
          - id: draft
            type: agent
            agent_id: reminder_writer
            task_id: draft_reminder
            inputs:
              customer_name: "{{ customer.name }}"
              customer_email: "{{ customer.email }}"
              invoice_text: "{{ customer.invoice_text }}"
              total: "{{ customer.total_text }}"
---
# Zahlungserinnerungen

1. Liest die CSV (`invoice, customer, email, amount, due, paid`).
2. Filtert unbezahlte Rechnungen mit Fälligkeit vor heute, gruppiert sie pro Kunde (inkl. Gesamtsumme) und baut eine Prüf-Liste.
3. Zeigt die Liste in einer Prüfung; der Mensch entscheidet pro Lauf: `ok` = Entwürfe anlegen, `cancel` = nichts tun.
4. Nach `ok` entwirft pro Kunde eine freundliche Zahlungserinnerung (eine pro Kunde, alle offenen Rechnungen im Text, nicht eine pro Rechnung). Ergebnis: Liste der Entwürfe. Nichts wird gesendet.

```python
def filter_group(rows):
    from datetime import date, datetime

    today = date.today().isoformat()
    groups = {}
    skipped = 0
    for r in rows:
        due = (r.get("due") or "").strip()
        paid = (r.get("paid") or "").strip().lower()
        name = (r.get("customer") or "").strip()
        email = (r.get("email") or "").strip()
        inv = (r.get("invoice") or "").strip()
        amount_s = (r.get("amount") or "").strip().replace(",", ".")
        if paid in ("yes", "y", "true", "1", "paid", "bezahlt"):
            continue
        if not name or not due:
            skipped += 1
            continue
        try:
            datetime.strptime(due, "%Y-%m-%d")
        except ValueError:
            skipped += 1
            continue
        if due >= today:
            continue
        try:
            amount = float(amount_s)
        except ValueError:
            skipped += 1
            continue
        if name not in groups:
            groups[name] = {"name": name, "email": email, "invoices": [], "total": 0.0}
        g = groups[name]
        if not g["email"] and email:
            g["email"] = email
        g["invoices"].append({"invoice": inv, "amount": amount_s, "due": due})
        g["total"] += amount
    out = []
    for g in groups.values():
        total_s = f"{g['total']:.2f}".replace(".", ",") + " €"
        lines = []
        for i in g["invoices"]:
            amt = i["amount"].replace(".", ",")
            lines.append(f"{i['invoice']} — {amt} € — fällig {i['due']}")
        invoice_text = "\n".join(lines)
        out.append({
            "name": g["name"],
            "email": g["email"],
            "invoice_text": invoice_text,
            "total_text": total_s,
            "count": len(g["invoices"]),
        })
    report_lines = []
    for g in out:
        report_lines.append(f"**{g['name']}** ({g['email']}) — {g['count']} offene Rechnung(en) — gesamt {g['total_text']}")
        report_lines.append(g["invoice_text"])
    report = "\n\n".join(report_lines) if report_lines else "Keine überfälligen, unbezahlten Rechnungen gefunden."
    if skipped:
        report += f"\n\n({skipped} Zeile(n) übersprungen: fehlendes Fälligkeitsdatum/Kunde oder unlesbarer Betrag.)"
    return {"customers": out, "report_text": report}
```
````

````markdown
---
name: draft_reminder
description: "Drafts one friendly German payment reminder for one customer, from their list of open overdue invoices."
input_variables:
  - customer_name
  - customer_email
  - invoice_text
  - total
output_format: json
output_schema:
  type: object
  properties:
    subject:
      type: string
      description: "Betreff der Erinnerung"
    body:
      type: string
      description: "Freundliche Zahlungserinnerung mit allen offenen Rechnungen und der Gesamtsumme"
  required: [subject, body]
---
Schreibe eine freundliche, höfliche Zahlungserinnerung für den Kunden {{ customer_name }} ({{ customer_email }}).

Offene, überfällige Rechnungen:
{{ invoice_text }}

Gesamtsumme: {{ total }}

Der Text muss:
- Freundlich und höflich sein, keine Drohungen, keine Fristen erfinden
- Jede Rechnung mit Nummer, Betrag und Fälligkeit nennen und die Gesamtsumme aufführen
- Mit einem freundlichen Gruß und einer Unterschrift enden
- Keine Angaben erfinden, die nicht in der Liste stehen

Antworte nur als JSON-Objekt mit den Feldern subject und body.
````

````markdown
---
name: reminder_writer
model: "default"
max_tool_turns: 0
tools: []
skills: []
options:
  num_ctx: default
  think: false
---
Du schreibst kurze, freundliche deutsche Zahlungserinnerungen an Kunden.
Du verwendest ausschließlich die Daten aus dem Auftrag; du erfindest keine Beträge, Fristen oder Namen.
Du schreibst nur den Erinnerungstext (Betreff und Body) als JSON.
````

The check finds no problems.

Trial run with the example inputs: ran for real: analyze_tabular_file, script filter_group; samples for: review, draft × 2.

**Before you save: the design**

What the flow does, step by step:

- `read`: tool `analyze_tabular_file`, no model
- `groups`: script `filter_group`, no model
- `review`: a person reviews (decision)
- `draft_if_ok`: if steps.review.decision == 'ok'
  then:
    - `per_customer`: repeats for each item of {{ steps.groups.customers }}
      - `draft`: model: agent `reminder_writer` (gemma4:12b, thinking off, no tools), task `draft_reminder`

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
