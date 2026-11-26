# Run record: Build a flow

| | |
|---|---|
| Flow | Build a flow (`vaf_build_flow`) |
| Run | `50d2e8b7-5470-48b9-9f47-f54523b6138e` |
| Status | **completed** |
| Started | 2026-11-26 18:11:43 |
| Last change | 2026-11-26 18:24:34 (12 min 51 s) |
| Session | `flow-vaf_build_flow-ab983bcc` |
| Record made | 2026-11-26 18:24:34 |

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

- Started 2026-11-26 18:11:43, ended 2026-11-26 18:11:43

Inputs:

```json
{
  "current_flow": ""
}
```

| Time | Tool | Arguments | Approval | Ran | Result |
|---|---|---|---|---|---|
| 2026-11-26 18:11:43 | `flow_building_blocks` | {"current_flow": ""} | not needed | yes | Agents of this project (agent_id): - code_review_agent (model gemma4:12b; 1 tool(s); context 32,768 tokens) - data_extractor (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off) - document_designer (model gemma4:12b; 7 tool(s); context 32,768 tokens) - email_manager (model gemma4:12b; 12 tool(s); context 32,768 tokens) - letter_writer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off) - proofreader (model gemma4:12b; no tools: te… |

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

### 2. `draft` · agent · completed · 12 min 50 s

- Started 2026-11-26 18:11:43, ended 2026-11-26 18:24:34

Inputs:

```json
{
  "request": "Ein Flow für Zahlungserinnerungen: Aus einer CSV-Datei mit Rechnungen die überfälligen und noch nicht bezahlten finden (Fälligkeit vor heute), mir die Liste zur Prüfung zeigen, und nach meinem OK pro Kunde eine freundliche Zahlungserinnerung entwerfen: eine pro Kunde, mit all seinen offenen Rechnungen darin, nicht eine pro Rechnung. Nur Entwürfe, nichts senden.\n\nDie CSV sieht so aus:\ninvoice,customer,email,amount,due,paid\nR-101,Bäckerei Krume,info@krume.example,240.00,2026-09-15,no",
  "current_flow": "",
  "flow_name": "",
  "building_blocks": "Agents of this project (agent_id):\n- code_review_agent (model gemma4:12b; 1 tool(s); context 32,768 tokens)\n- data_extractor (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)\n- document_designer (model gemma4:12b; 7 tool(s); context 32,768 tokens)\n- email_manager (model gemma4:12b; 12 tool(s); context 32,768 tokens)\n- letter_writer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)\n- proofreader (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)\n- tabular_file_agent (model gemma4:12b; 1 tool(s); context 32,768 tokens)\n- tabular_file_sub_agent (model gemma4:12b; 5 tool(s); context 32,768 tokens)\n- text_summarizer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)\n- trip_planner (model gemma4:12b; 5 tool(s); context 32,768 tokens)\n- vaf_default (model gemma4:12b; 29 tool(s); context 32,768 tokens)\n- vaf_image_analyzer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens)\n- vaf_knowledge_analyzer (model gemma4:12b; 8 tool(s); context 32,768 tokens; thinking medium)\n- vaf_max (model gemma4:12b; 1 tool(s); context 32,768 tokens)\n- vaf_session_summarizer (model gemma4:12b; 2 tool(s); context 32,768 tokens)\n- vaf_slim (model gemma4:12b; 8 tool(s); context 32,768 tokens)\n- zeugnis_pruefer (model gemma4:12b; 4 tool(s); context 32,768 tokens)\n- zeugnis_schreiber (model gemma4:12b; 1 tool(s); context 32,768 tokens)\n\nTasks of this project (task_id(variables) -> answer fields):\n- check_destination(home, destination, travel_mode, saturday, sunday) -> {destination, distance_km, highlight, max_temp_c, rain_probability, travel_minutes, weather}: Travel time and weekend weather of one destination, as data a script can rank.\n- classify_message(message) -> {mood, reason, team, urgent}: The same three questions as the decision step of 'Compare decision and agent', answered by a model that writes JSON.\n- combine_summaries(document, focus, summaries) -> text: One overview of a document from the summaries of its parts.\n- day_plan(destination, date, weather, travel, style, wishes) -> text: A one-day plan for a destination, fitted to the weather and the traveller's wishes.\n- draft_reply(email, intent) -> {body, email_id, sender, subject, summary, to}: A reply to one email as data (to, subject, body), not sent; a review step or the user
… (15,185 more characters)
```

- Agent: model `inkling-2-mini`, agent `vaf_builder`, task `vaf_draft_flow`, 1 model call(s), 16,933 tokens in, 18,038 out, session `flow-vaf_build_flow-ab983bcc`
- Speed: prefill 365 tokens/s (46.4 s), generation 24.9 tokens/s (723.8 s)
- Options: {"num_ctx": 65536, "temperature": 1.0, "top_p": 1.0, "top_k": 0}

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
… (13,471 more characters)
```

Thinking:

```text
Let me design the flow.

Requirements:
- Input: file (invoices.csv). The example input: `file: invoices.csv` — so an input named... The declared inputs must have names as letters/digits/_. Example says "file: invoices.csv" — likely the input is a file-type input. The task says: "The person will try the flow on these values; declare its inputs with these names". So the input is named `file` with type file? "EMail Adresse" is `name: email_adresse` with label "EMail Adresse". So the name "file" — the example shows "file: invoices.csv". So input name: `file`, type: file, label: maybe "CSV-Datei mit Rechnungen" or "Invoice file". German flow — the request is in German. The flow UI is probably German (the example zeugnis tasks are German). I'll write the flow in German, since the request is German.

Flow steps:
1. tool: analyze_tabular_file with file_path: {{ inputs.file }} → rows.
2. script: filter overdue & unpaid (due < today). Need today's date — use get_current_datetime tool step. Actually script could get date via tool. Tool step get_current_datetime returns date. Then script filters invoices: due < date and paid not in (yes, true, 1). Group by customer.
3. hitl: show the list of overdue invoices/customers for review. The review form could show... The user wants "mir die Liste zur Prüfung zeigen, und nach meinem OK pro Kunde eine freundliche Zahlungserinnerung entwerfen". So after review OK, draft per customer.

Design:
- Step 1: tool analyze_tabular_file(file_path: {{ inputs
… (53,026 more characters)
```

Answer:

````text
Ich habe den Flow entworfen: eine CSV-Datei wird eingelesen, per Skript die unbezahlten Rechnungen vor heute gesammelt und pro Kunde gruppiert, die Liste erscheint in einer Prüfungs-Ansicht (`hitl`), und erst nach Ihrem OK entsteht in einer Schleife pro Kunde ein Entwurf (ein Task mit `letter_writer`). Nichts wird verschickt.

Da es noch keinen passenden Task gibt, lege ich `draft_payment_reminder` an (JSON mit `subject`/`body`); passend wird der Tool-freie Textagent `letter_writer` aus dem Projekt verwendet.

```markdown
---
name: Zahlungserinnerungen
description: Findet überfällige, unbezahlte Rechnungen in einer CSV-Datei, zeigt sie zur Prüfung und entwirft nach freiem OK eine freundliche Zahlungserinnerung pro Kunde (nur Entwürfe, nichts wird verschickt).
inputs:
  - name: file
    type: file
    label: CSV-Datei mit Rechnungen
    description: "Spalten: invoice, customer, email, amount, due, paid"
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
  - id: overdue
    type: script
    script: overdue_invoices
    execution_mode: python
    inputs:
      rows: "{{ steps.read.rows }}"
      today: "{{ steps.today.date }}"
  - id: review
    type: hitl
    message: |-
      **Überfällige, unbezahlte Rechnungen**

      {{ steps.overdue.summary }}

      **{{ steps.overdue.count }} Kunden** mit **{{ steps.overdue.invoice_count }} Rechnungen**.
      Klicken Sie auf **freigeben**, um pro Kunde einen freundlichen Zahlungserinnerungs-Entwurf zu erstellen (nichts wird verschickt).
    form:
      - name: decision
        type: buttons
        options: [freigeben, abbrechen]
  - id: route
    type: condition
    condition: "steps.review.decision == 'freigeben'"
    then:
      - id: drafts
        type: loop
        over: "{{ steps.overdue.customers }}"
        item_var: customer
        steps:
          - id: draft
            type: agent
            agent_id: letter_writer
            task_id: draft_payment_reminder
            inputs:
              customer_name: "{{ customer.customer }}"
              email: "{{ customer.email }}"
              invoices_text: "{{ customer.invoices_text }}"
              total_text: "{{ customer.total_text }}"
---

# Zahlungserinnerungen

Liest eine CSV mit Rechnungen (`invoice, customer, email, amount, due, paid`), filtert unbezahlte Rechnungen vor heute, gruppiert sie pro Kunde und zeigt die Liste in der Prüfungs-Ansicht. Nach **freigeben** entstehen pro Kunde genau eine Zahlungserinnerung als Entwurf (Subject + Body). Kein Versand.

- Der Einstieg verlangt nur die Datei (`file`).
- Zeilen mit unlesbarer Fälligkeit werden gezählt und in der Liste ausgewiesen, nicht stumm verworfen.
- Bei „abbrechen“ entsteht nichts.

```python
def overdue_invoices(rows, today):
    from datetime import date
    if not isinstance(rows, list):
        raise ValueError("rows must be a list, got %s
… (3,459 more characters)
````

Result:

````text
Ich habe den Flow entworfen: eine CSV-Datei wird eingelesen, per Skript die unbezahlten Rechnungen vor heute gesammelt und pro Kunde gruppiert, die Liste erscheint in einer Prüfungs-Ansicht (`hitl`), und erst nach Ihrem OK entsteht in einer Schleife pro Kunde ein Entwurf (ein Task mit `letter_writer`). Nichts wird verschickt.

Da es noch keinen passenden Task gibt, lege ich `draft_payment_reminder` an (JSON mit `subject`/`body`); passend wird der Tool-freie Textagent `letter_writer` aus dem Projekt verwendet.

```markdown
---
name: Zahlungserinnerungen
description: Findet überfällige, unbezahlte Rechnungen in einer CSV-Datei, zeigt sie zur Prüfung und entwirft nach freiem OK eine freundliche Zahlungserinnerung pro Kunde (nur Entwürfe, nichts wird verschickt).
inputs:
  - name: file
    type: file
    label: CSV-Datei mit Rechnungen
    description: "Spalten: invoice, customer, email, amount, due, paid"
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
  - id: overdue
    type: script
    script: overdue_invoices
    execution_mode: python
    inputs:
      rows: "{{ steps.read.rows }}"
      today: "{{ steps.today.date }}"
  - id: review
    type: hitl
    message: |-
      **Überfällige, unbezahlte Rechnungen**

      {{ steps.overdue.summary }}

      **{{ steps.overdue.count }} Kunden** mit **{{ steps.overdue.invoice_count }} Rechnungen**.
      Klicken Sie auf **freigeben**, um pro Kunde einen freundlichen Zahlungserinnerungs-Entwurf zu erstellen (nichts wird verschickt).
    form:
      - name: decision
        type: buttons
        options: [freigeben, abbrechen]
  - id: route
    type: condition
    condition: "steps.review.decision == 'freigeben'"
    then:
      - id: drafts
        type: loop
        over: "{{ steps.overdue.customers }}"
        item_var: customer
        steps:
          - id: draft
            type: agent
            agent_id: letter_writer
            task_id: draft_payment_reminder
            inputs:
              customer_name: "{{ customer.customer }}"
              email: "{{ customer.email }}"
              invoices_text: "{{ customer.invoices_text }}"
              total_text: "{{ customer.total_text }}"
---

# Zahlungserinnerungen

Liest eine CSV mit Rechnungen (`invoice, customer, email, amount, due, paid`), filtert unbezahlte Rechnungen vor heute, gruppiert sie pro Kunde und zeigt die Liste in der Prüfungs-Ansicht. Nach **freigeben** entstehen pro Kunde genau eine Zahlungserinnerung als Entwurf (Subject + Body). Kein Versand.

- Der Einstieg verlangt nur die Datei (`file`).
- Zeilen mit unlesbarer Fälligkeit werden gezählt und in der Liste ausgewiesen, nicht stumm verworfen.
- Bei „abbrechen“ entsteht nichts.

```python
def overdue_invoices(rows, today):
    from datetime import date
    if not isinstance(rows, list):
        raise ValueError("rows must be a list, got %s
… (3,459 more characters)
````

### 3. `check_1` · tool · completed · 0.2 s

- Started 2026-11-26 18:24:34, ended 2026-11-26 18:24:34

Inputs:

````json
{
  "flow_text": "Ich habe den Flow entworfen: eine CSV-Datei wird eingelesen, per Skript die unbezahlten Rechnungen vor heute gesammelt und pro Kunde gruppiert, die Liste erscheint in einer Prüfungs-Ansicht (`hitl`), und erst nach Ihrem OK entsteht in einer Schleife pro Kunde ein Entwurf (ein Task mit `letter_writer`). Nichts wird verschickt.\n\nDa es noch keinen passenden Task gibt, lege ich `draft_payment_reminder` an (JSON mit `subject`/`body`); passend wird der Tool-freie Textagent `letter_writer` aus dem Projekt verwendet.\n\n```markdown\n---\nname: Zahlungserinnerungen\ndescription: Findet überfällige, unbezahlte Rechnungen in einer CSV-Datei, zeigt sie zur Prüfung und entwirft nach freiem OK eine freundliche Zahlungserinnerung pro Kunde (nur Entwürfe, nichts wird verschickt).\ninputs:\n  - name: file\n    type: file\n    label: CSV-Datei mit Rechnungen\n    description: \"Spalten: invoice, customer, email, amount, due, paid\"\noutput: route\nsteps:\n  - id: read\n    type: tool\n    tool: analyze_tabular_file\n    inputs:\n      file_path: \"{{ inputs.file }}\"\n  - id: today\n    type: tool\n    tool: get_current_datetime\n  - id: overdue\n    type: script\n    script: overdue_invoices\n    execution_mode: python\n    inputs:\n      rows: \"{{ steps.read.rows }}\"\n      today: \"{{ steps.today.date }}\"\n  - id: review\n    type: hitl\n    message: |-\n      **Überfällige, unbezahlte Rechnungen**\n\n      {{ steps.overdue.summary }}\n\n      **{{ steps.overdue.count }} Kunden** mit **{{ steps.overdue.invoice_count }} Rechnungen**.\n      Klicken Sie auf **freigeben**, um pro Kunde einen freundlichen Zahlungserinnerungs-Entwurf zu erstellen (nichts wird verschickt).\n    form:\n      - name: decision\n        type: buttons\n        options: [freigeben, abbrechen]\n  - id: route\n    type: condition\n    condition: \"steps.review.decision == 'freigeben'\"\n    then:\n      - id: drafts\n        type: loop\n        over: \"{{ steps.overdue.customers }}\"\n        item_var: customer\n        steps:\n          - id: draft\n            type: agent\n            agent_id: letter_writer\n            task_id: draft_payment_reminder\n            inputs:\n              customer_name: \"{{ customer.customer }}\"\n              email: \"{{ customer.email }}\"\n              invoices_text: \"{{ customer.invoices_text }}\"\n              total_text: \"{{ customer.total_text }}\"\n---\n\n# Zahlungserinnerungen\n\nLiest eine CSV mit Rechnungen (`invoice, customer, email, amount, due, paid`), filtert unbezahlte Rechnungen vor heute, gruppiert sie pro Kunde und zeigt die Liste in der Prüfungs-Ansicht. Nach **freigeben** entstehen pro Kunde genau eine Zahlungserinnerung als Entwurf (Subject + Body). Kein Versand.\n\n- Der Einstieg verlangt nur die Datei (`file`).\n- Zeilen mit unlesbarer Fälligkeit werden gezählt und in der Liste ausgewiesen, nicht stumm verworfen.\n- Bei „abbrechen“ entsteht nichts.\n\n```python\ndef overdue_invoices(rows, today):\n    fro
… (3,854 more characters)
````

| Time | Tool | Arguments | Approval | Ran | Result |
|---|---|---|---|---|---|
| 2026-11-26 18:24:34 | `check_flow_draft` | {"flow_text": "Ich habe den Flow entworfen: eine CSV-Datei wird eingelesen, per Skript die unbezahlten Rechnungen vor h… | not needed | yes | {"errors": 0, "warnings": 0, "report": "No problems found.", "answer": "Ich habe den Flow entworfen: eine CSV-Datei wird eingelesen, per Skript die unbezahlten Rechnungen vor heute gesammelt und pro Kunde gruppiert, die Liste erscheint in einer Prüfungs-Ansicht (`hitl`), und erst nach Ihrem OK entsteht in einer Schleife pro Kunde ein Entwurf (ein Task mit `letter_writer`). Nichts wird verschickt.\n\nDa es noch keinen passenden Task gibt, lege ich `draft_payment_reminder` an (JSON mit `subject`/… |

Result:

````json
{
  "errors": 0,
  "warnings": 0,
  "report": "No problems found.",
  "answer": "Ich habe den Flow entworfen: eine CSV-Datei wird eingelesen, per Skript die unbezahlten Rechnungen vor heute gesammelt und pro Kunde gruppiert, die Liste erscheint in einer Prüfungs-Ansicht (`hitl`), und erst nach Ihrem OK entsteht in einer Schleife pro Kunde ein Entwurf (ein Task mit `letter_writer`). Nichts wird verschickt.\n\nDa es noch keinen passenden Task gibt, lege ich `draft_payment_reminder` an (JSON mit `subject`/`body`); passend wird der Tool-freie Textagent `letter_writer` aus dem Projekt verwendet.\n\n```markdown\n---\nname: Zahlungserinnerungen\ndescription: Findet überfällige, unbezahlte Rechnungen in einer CSV-Datei, zeigt sie zur Prüfung und entwirft nach freiem OK eine freundliche Zahlungserinnerung pro Kunde (nur Entwürfe, nichts wird verschickt).\ninputs:\n  - name: file\n    type: file\n    label: CSV-Datei mit Rechnungen\n    description: \"Spalten: invoice, customer, email, amount, due, paid\"\noutput: route\nsteps:\n  - id: read\n    type: tool\n    tool: analyze_tabular_file\n    inputs:\n      file_path: \"{{ inputs.file }}\"\n  - id: today\n    type: tool\n    tool: get_current_datetime\n  - id: overdue\n    type: script\n    script: overdue_invoices\n    execution_mode: python\n    inputs:\n      rows: \"{{ steps.read.rows }}\"\n      today: \"{{ steps.today.date }}\"\n  - id: review\n    type: hitl\n    message: |-\n      **Überfällige, unbezahlte Rechnungen**\n\n      {{ steps.overdue.summary }}\n\n      **{{ steps.overdue.count }} Kunden** mit **{{ steps.overdue.invoice_count }} Rechnungen**.\n      Klicken Sie auf **freigeben**, um pro Kunde einen freundlichen Zahlungserinnerungs-Entwurf zu erstellen (nichts wird verschickt).\n    form:\n      - name: decision\n        type: buttons\n        options: [freigeben, abbrechen]\n  - id: route\n    type: condition\n    condition: \"steps.review.decision == 'freigeben'\"\n    then:\n      - id: drafts\n        type: loop\n        over: \"{{ steps.overdue.customers }}\"\n        item_var: customer\n        steps:\n          - id: draft\n            type: agent\n            agent_id: letter_writer\n            task_id: draft_payment_reminder\n            inputs:\n              customer_name: \"{{ customer.customer }}\"\n              email: \"{{ customer.email }}\"\n              invoices_text: \"{{ customer.invoices_text }}\"\n              total_text: \"{{ customer.total_text }}\"\n---\n\n# Zahlungserinnerungen\n\nLiest eine CSV mit Rechnungen (`invoice, customer, email, amount, due, paid`), filtert unbezahlte Rechnungen vor heute, gruppiert sie pro Kunde und zeigt die Liste in der Prüfungs-Ansicht. Nach **freigeben** entstehen pro Kunde genau eine Zahlungserinnerung als Entwurf (Subject + Body). Kein Versand.\n\n- Der Einstieg verlangt nur die Datei (`file`).\n- Zeilen mit unlesbarer Fälligkeit werden gezählt und in der Liste ausgewiesen, nicht stumm verworfen.\n- Bei „abbrechen“ entsteht ni
… (11,212 more characters)
````

### 4. `round_2` · condition · completed · 0.0 s

- Started 2026-11-26 18:24:34, ended 2026-11-26 18:24:34

Inputs:

```json
{
  "condition": false,
  "branch": "else"
}
```

### 5. `review` · condition · completed · 0.0 s

- Started 2026-11-26 18:24:34, ended 2026-11-26 18:24:34

Inputs:

```json
{
  "condition": false,
  "branch": "else"
}
```

### 6. `result` · script · completed · 0.0 s

- Started 2026-11-26 18:24:34, ended 2026-11-26 18:24:34

Inputs:

````json
{
  "check": {
    "errors": 0,
    "warnings": 0,
    "report": "No problems found.",
    "answer": "Ich habe den Flow entworfen: eine CSV-Datei wird eingelesen, per Skript die unbezahlten Rechnungen vor heute gesammelt und pro Kunde gruppiert, die Liste erscheint in einer Prüfungs-Ansicht (`hitl`), und erst nach Ihrem OK entsteht in einer Schleife pro Kunde ein Entwurf (ein Task mit `letter_writer`). Nichts wird verschickt.\n\nDa es noch keinen passenden Task gibt, lege ich `draft_payment_reminder` an (JSON mit `subject`/`body`); passend wird der Tool-freie Textagent `letter_writer` aus dem Projekt verwendet.\n\n```markdown\n---\nname: Zahlungserinnerungen\ndescription: Findet überfällige, unbezahlte Rechnungen in einer CSV-Datei, zeigt sie zur Prüfung und entwirft nach freiem OK eine freundliche Zahlungserinnerung pro Kunde (nur Entwürfe, nichts wird verschickt).\ninputs:\n  - name: file\n    type: file\n    label: CSV-Datei mit Rechnungen\n    description: \"Spalten: invoice, customer, email, amount, due, paid\"\noutput: route\nsteps:\n  - id: read\n    type: tool\n    tool: analyze_tabular_file\n    inputs:\n      file_path: \"{{ inputs.file }}\"\n  - id: today\n    type: tool\n    tool: get_current_datetime\n  - id: overdue\n    type: script\n    script: overdue_invoices\n    execution_mode: python\n    inputs:\n      rows: \"{{ steps.read.rows }}\"\n      today: \"{{ steps.today.date }}\"\n  - id: review\n    type: hitl\n    message: |-\n      **Überfällige, unbezahlte Rechnungen**\n\n      {{ steps.overdue.summary }}\n\n      **{{ steps.overdue.count }} Kunden** mit **{{ steps.overdue.invoice_count }} Rechnungen**.\n      Klicken Sie auf **freigeben**, um pro Kunde einen freundlichen Zahlungserinnerungs-Entwurf zu erstellen (nichts wird verschickt).\n    form:\n      - name: decision\n        type: buttons\n        options: [freigeben, abbrechen]\n  - id: route\n    type: condition\n    condition: \"steps.review.decision == 'freigeben'\"\n    then:\n      - id: drafts\n        type: loop\n        over: \"{{ steps.overdue.customers }}\"\n        item_var: customer\n        steps:\n          - id: draft\n            type: agent\n            agent_id: letter_writer\n            task_id: draft_payment_reminder\n            inputs:\n              customer_name: \"{{ customer.customer }}\"\n              email: \"{{ customer.email }}\"\n              invoices_text: \"{{ customer.invoices_text }}\"\n              total_text: \"{{ customer.total_text }}\"\n---\n\n# Zahlungserinnerungen\n\nLiest eine CSV mit Rechnungen (`invoice, customer, email, amount, due, paid`), filtert unbezahlte Rechnungen vor heute, gruppiert sie pro Kunde und zeigt die Liste in der Prüfungs-Ansicht. Nach **freigeben** entstehen pro Kunde genau eine Zahlungserinnerung als Entwurf (Subject + Body). Kein Versand.\n\n- Der Einstieg verlangt nur die Datei (`file`).\n- Zeilen mit unlesbarer Fälligkeit werden gezählt und in der Liste ausgewiesen, nicht stumm verworfen.\n- Bei „a
… (11,295 more characters)
````

Result:

`````text
````markdown
---
name: Zahlungserinnerungen
description: Findet überfällige, unbezahlte Rechnungen in einer CSV-Datei, zeigt sie zur Prüfung und entwirft nach freiem OK eine freundliche Zahlungserinnerung pro Kunde (nur Entwürfe, nichts wird verschickt).
inputs:
  - name: file
    type: file
    label: CSV-Datei mit Rechnungen
    description: "Spalten: invoice, customer, email, amount, due, paid"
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
  - id: overdue
    type: script
    script: overdue_invoices
    execution_mode: python
    inputs:
      rows: "{{ steps.read.rows }}"
      today: "{{ steps.today.date }}"
  - id: review
    type: hitl
    message: |-
      **Überfällige, unbezahlte Rechnungen**

      {{ steps.overdue.summary }}

      **{{ steps.overdue.count }} Kunden** mit **{{ steps.overdue.invoice_count }} Rechnungen**.
      Klicken Sie auf **freigeben**, um pro Kunde einen freundlichen Zahlungserinnerungs-Entwurf zu erstellen (nichts wird verschickt).
    form:
      - name: decision
        type: buttons
        options: [freigeben, abbrechen]
  - id: route
    type: condition
    condition: "steps.review.decision == 'freigeben'"
    then:
      - id: drafts
        type: loop
        over: "{{ steps.overdue.customers }}"
        item_var: customer
        steps:
          - id: draft
            type: agent
            agent_id: letter_writer
            task_id: draft_payment_reminder
            inputs:
              customer_name: "{{ customer.customer }}"
              email: "{{ customer.email }}"
              invoices_text: "{{ customer.invoices_text }}"
              total_text: "{{ customer.total_text }}"
---

# Zahlungserinnerungen

Liest eine CSV mit Rechnungen (`invoice, customer, email, amount, due, paid`), filtert unbezahlte Rechnungen vor heute, gruppiert sie pro Kunde und zeigt die Liste in der Prüfungs-Ansicht. Nach **freigeben** entstehen pro Kunde genau eine Zahlungserinnerung als Entwurf (Subject + Body). Kein Versand.

- Der Einstieg verlangt nur die Datei (`file`).
- Zeilen mit unlesbarer Fälligkeit werden gezählt und in der Liste ausgewiesen, nicht stumm verworfen.
- Bei „abbrechen“ entsteht nichts.

```python
def overdue_invoices(rows, today):
    from datetime import date
    if not isinstance(rows, list):
        raise ValueError("rows must be a list, got %s" % type(rows).__name__)
    today_d = date.fromisoformat(today)
    groups = {}
    skipped = 0
    for row in rows:
        if not isinstance(row, dict):
            skipped += 1
            continue
        paid = str(row.get("paid", "")).strip().lower()
        if paid in ("yes", "y", "true", "1", "paid", "ja", "wahr"):
            continue
        due = str(row.get("due", "")).strip()
        try:
            due_d = date.fromisoformat(due)
        except ValueError:
            skipped += 1
            c
… (4,825 more characters)
`````

## Result

From: `result`

`````text
````markdown
---
name: Zahlungserinnerungen
description: Findet überfällige, unbezahlte Rechnungen in einer CSV-Datei, zeigt sie zur Prüfung und entwirft nach freiem OK eine freundliche Zahlungserinnerung pro Kunde (nur Entwürfe, nichts wird verschickt).
inputs:
  - name: file
    type: file
    label: CSV-Datei mit Rechnungen
    description: "Spalten: invoice, customer, email, amount, due, paid"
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
  - id: overdue
    type: script
    script: overdue_invoices
    execution_mode: python
    inputs:
      rows: "{{ steps.read.rows }}"
      today: "{{ steps.today.date }}"
  - id: review
    type: hitl
    message: |-
      **Überfällige, unbezahlte Rechnungen**

      {{ steps.overdue.summary }}

      **{{ steps.overdue.count }} Kunden** mit **{{ steps.overdue.invoice_count }} Rechnungen**.
      Klicken Sie auf **freigeben**, um pro Kunde einen freundlichen Zahlungserinnerungs-Entwurf zu erstellen (nichts wird verschickt).
    form:
      - name: decision
        type: buttons
        options: [freigeben, abbrechen]
  - id: route
    type: condition
    condition: "steps.review.decision == 'freigeben'"
    then:
      - id: drafts
        type: loop
        over: "{{ steps.overdue.customers }}"
        item_var: customer
        steps:
          - id: draft
            type: agent
            agent_id: letter_writer
            task_id: draft_payment_reminder
            inputs:
              customer_name: "{{ customer.customer }}"
              email: "{{ customer.email }}"
              invoices_text: "{{ customer.invoices_text }}"
              total_text: "{{ customer.total_text }}"
---

# Zahlungserinnerungen

Liest eine CSV mit Rechnungen (`invoice, customer, email, amount, due, paid`), filtert unbezahlte Rechnungen vor heute, gruppiert sie pro Kunde und zeigt die Liste in der Prüfungs-Ansicht. Nach **freigeben** entstehen pro Kunde genau eine Zahlungserinnerung als Entwurf (Subject + Body). Kein Versand.

- Der Einstieg verlangt nur die Datei (`file`).
- Zeilen mit unlesbarer Fälligkeit werden gezählt und in der Liste ausgewiesen, nicht stumm verworfen.
- Bei „abbrechen“ entsteht nichts.

```python
def overdue_invoices(rows, today):
    from datetime import date
    if not isinstance(rows, list):
        raise ValueError("rows must be a list, got %s" % type(rows).__name__)
    today_d = date.fromisoformat(today)
    groups = {}
    skipped = 0
    for row in rows:
        if not isinstance(row, dict):
            skipped += 1
            continue
        paid = str(row.get("paid", "")).strip().lower()
        if paid in ("yes", "y", "true", "1", "paid", "ja", "wahr"):
            continue
        due = str(row.get("due", "")).strip()
        try:
            due_d = date.fromisoformat(due)
        except ValueError:
            skipped += 1
            continue
        if due_d >= today_d:
            continue
        amount_raw = str(row.get("amount", "")).strip()
        try:
            amount_num = float(amount_raw.replace(",", "."))
        except ValueError:
            amount_num = 0.0
        cust = str(row.get("customer", "")).strip() or "Unbekannt"
        email = str(row.get("email", "")).strip()
        g = groups.setdefault(cust, {"customer": cust, "email": email, "invoices": [], "total": 0.0})
        if not g["email"] and email:
            g["email"] = email
        g["invoices"].append({"invoice": str(row.get("invoice", "")).strip(), "amount": amount_raw, "due": due})
        g["total"] += amount_num
    customers = []
    for g in groups.values():
        g["invoices"].sort(key=lambda i: i["due"])
        g["invoices_text"] = " | ".join("%s: %s EUR (fällig %s)" % (i["invoice"], i["amount"], i["due"]) for i in g["invoices"])
        g["total_text"] = "%.2f" % g["total"]
        customers.append(g)
    lines = []
    for g in customers:
        lines.append("- **%s** (%s): %d Rechnung(en), Gesamt: %s EUR" % (g["customer"], g["email"] or "keine E-Mail", len(g["invoices"]), g["total_text"]))
        lines.append("  " + g["invoices_text"])
    if skipped:
        lines.append("Achtung: %d Zeile(n) uebersprungen (ungueltige Fälligkeit o.ae.)." % skipped)
    summary = "\n".join(lines) if lines else "Keine überfälligen, unbezahlten Rechnungen gefunden."
    return {"customers": customers, "count": len(customers), "invoice_count": sum(len(g["invoices"]) for g in customers), "skipped": skipped, "summary": summary}
```
````

````markdown
---
name: draft_payment_reminder
description: Entwirft eine freundliche Zahlungserinnerung für genau einen Kunden mit all seinen offenen, überfälligen Rechnungen. Nur Entwurf, nichts wird gesendet.
input_variables: [customer_name, email, invoices_text, total_text]
output_format: json
output_schema:
  type: object
  properties:
    subject:
      type: string
      description: "Betreffzeile der Zahlungserinnerung"
    body:
      type: string
      description: "Freundlicher Brief-Text auf Deutsch mit Kundenname, alle Rechnungen und Gesamtbetrag"
  required: [subject, body]
---
Du schreibst eine freundliche Zahlungserinnerung (nur ein Entwurf, der nicht gesendet wird) für genau einen Kunden.

Kunde: {{ customer_name }}
E-Mail des Kunden: {{ email }}
Gesamtbetrag: {{ total_text }} EUR
Offene Rechnungen (fällig vor heute, nicht bezahlt):
{{ invoices_text }}

Regeln:
- Freundlicher, respektvoller Ton — nicht anklagend, kein Bedrängen
- Nenne jede Rechnung einzeln (Rechnungsnummer, Betrag, Fälligkeit) und den Gesamtbetrag einzeln
- Bitte um Zahlung oder Überweisung; weise auf die Fälligkeit hin
- Anrede "Sehr geehrte Damen und Herren", Schlussformel "Freundliche Grüße"
- Keine Erfindungen: nur nennen, was in den Angaben steht; keine Fristen, keine Leistungen erfinden
- Sprache: Deutsch, 8 bis 12 Sätze
````

The check finds no problems.

Trial run with the example inputs: ran for real: analyze_tabular_file, get_current_datetime, script overdue_invoices; samples for: review, draft × 2.

**Before you save: the design**

What the flow does, step by step:

- `read`: tool `analyze_tabular_file`, no model
- `today`: tool `get_current_datetime`, no model
- `overdue`: script `overdue_invoices`, no model
- `review`: a person reviews (decision)
- `route`: if steps.review.decision == 'freigeben'
  then:
    - `drafts`: repeats for each item of {{ steps.overdue.customers }}
      - `draft`: model: agent `letter_writer` (gemma4:12b, thinking off, no tools), task `draft_payment_reminder`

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
