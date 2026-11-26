# Run record: Build a flow

| | |
|---|---|
| Flow | Build a flow (`vaf_build_flow`) |
| Run | `b058b950-721b-45a8-88a1-a250055cd8aa` |
| Status | **completed** |
| Started | 2026-11-26 19:38:53 |
| Last change | 2026-11-26 19:55:37 (16 min 43 s) |
| Session | `flow-vaf_build_flow-a1daffb8` |
| Record made | 2026-11-26 19:55:37 |

## Summary

- 11 step(s), 3 agent call(s) with `qwen3.8:27b`
- 4 tool call(s), 0 with an approval decision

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

- Started 2026-11-26 19:38:53, ended 2026-11-26 19:38:53

Inputs:

```json
{
  "current_flow": ""
}
```

| Time | Tool | Arguments | Approval | Ran | Result |
|---|---|---|---|---|---|
| 2026-11-26 19:38:53 | `flow_building_blocks` | {"current_flow": ""} | not needed | yes | Agents of this project (agent_id): - code_review_agent (model gemma4:12b; 1 tool(s); context 32,768 tokens) - data_extractor (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off) - document_designer (model gemma4:12b; 7 tool(s); context 32,768 tokens) - email_manager (model gemma4:12b; 12 tool(s); context 32,768 tokens) - letter_writer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off) - proofreader (model gemma4:12b; no tools: te… |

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

### 2. `draft` · agent · completed · 9 min 43 s

- Started 2026-11-26 19:38:53, ended 2026-11-26 19:48:37

Inputs:

```json
{
  "request": "Ein Flow \"Collect sources\": frei lesbare, inhaltsstarke Artikel zu einem Thema finden, prüfen und nach meiner Auswahl in Knowledge aufnehmen.\n\nInputs: topic (das Thema), queries (list: Suchanfragen, eine pro Zeile), folder (Zielordner in knowledge/, Default \"quellen\").\n\nAblauf:\n1. Ein Loop über queries: websearch mit query und max_results 8.\n2. Ein Script fasst alle Treffer zusammen und entfernt doppelte URLs.\n3. Ein Loop über die Treffer: scrape_website mit url und max_chars 8000. on_error: collect, denn Paywalls und tote Links scheitern hier.\n4. Ein Script verbindet Treffer und gelesenen Text und sortiert aus, was gescheitert ist oder weniger als 2000 Zeichen hat (Abstract- und Landing-Pages).\n5. Ein Loop über die übrigen: ein Agent ohne Tools bewertet jeden Text zum Thema. Antwort als JSON: useful (true/false), kind (article, paper, landing, other), title, reason (ein Satz).\n6. Ein Review-Schritt zeigt mir eine Tabelle (Titel, URL, kind, reason) und ein Formularfeld keep vom Typ list, vorbelegt mit den URLs der nützlichen Quellen, eine pro Zeile. Ich lösche, was ich nicht will.\n7. Ein Loop über keep: knowledge_add mit source = URL und folder = inputs.folder, approve: true (der Review davor zeigt, was aufgenommen wird).",
  "current_flow": "",
  "flow_name": "",
  "building_blocks": "Agents of this project (agent_id):\n- code_review_agent (model gemma4:12b; 1 tool(s); context 32,768 tokens)\n- data_extractor (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)\n- document_designer (model gemma4:12b; 7 tool(s); context 32,768 tokens)\n- email_manager (model gemma4:12b; 12 tool(s); context 32,768 tokens)\n- letter_writer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)\n- proofreader (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)\n- tabular_file_agent (model gemma4:12b; 1 tool(s); context 32,768 tokens)\n- tabular_file_sub_agent (model gemma4:12b; 5 tool(s); context 32,768 tokens)\n- text_summarizer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)\n- trip_planner (model gemma4:12b; 5 tool(s); context 32,768 tokens)\n- vaf_default (model gemma4:12b; 29 tool(s); context 32,768 tokens)\n- vaf_image_analyzer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens)\n- vaf_knowledge_analyzer (model gemma4:12b; 8 tool(s); context 32,768 tokens; thinking medium)\n- vaf_max (model gemma4:12b; 1 tool(s); context 32,768 tokens)\n- vaf_session_summarizer (model gemma4:12b; 2 tool(s); context 32,768 tokens)\n- vaf_slim (model gemma4:12b; 8 tool(s); context 32,768 tokens)\n- zeugnis_pruefer (model gemma4:12b; 4 tool(s); context 32,768 tokens)\n- zeugnis_schreiber (model gemma4:12b; 1 tool(s); context 32,768 tokens)\n\nTasks of this project (task_id(variables) -> answer fields):\n- check_destination(home, destination, travel_mode, saturday, sunday) -> {destination, distance_km,
… (16,164 more characters)
```

- Agent: model `qwen3.8:27b`, agent `vaf_builder`, task `vaf_draft_flow`, 1 model call(s), 15,443 tokens in, 13,051 out, session `flow-vaf_build_flow-a1daffb8`
- Speed: prefill 302 tokens/s (51.1 s), generation 25.4 tokens/s (513.7 s), model load 18.5 s
- Options: {"num_ctx": 65536}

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

```text
Let me analyze the request. The user wants a flow "Collect sources" that:

1. Loops over queries: websearch with query and max_results 8
2. Script dedupes URLs
3. Loops over results: scrape_website with url and max_chars 8000, on_error: collect
4. Script joins results and text, filters failed or <2000 chars
5. Loops over rest: agent without tools evaluates each text. JSON: useful, kind, title, reason
6. Review step: table (title, url, kind, reason) and form field keep (list, prefilled with useful URLs)
7. Loop over keep: knowledge_add with source=URL, folder=inputs.folder, approve: true

Inputs: topic (textarea), queries (list, one per line), folder (default "quellen").

The agent for step 5 needs to be a no-tools agent. Looking at existing agents: data_extractor (no tools, thinking off), letter_writer, proofreader, text_summarizer, vaf_image_analyzer. None fit "evaluate a source on topic relevance". data_extractor is "text in, text out" — but our task needs JSON output. Actually any agent can run a task with output_format json. But data_extractor's name suggests extracting. Better to write a new agent: source_evaluator or source_assessor, no tools, thinking off (per-item evaluation in a loop). Actually per flow_authoring: "a step that only reads and writes text (classify, extract, summarize, rewrite) runs best on an agent with no tools". And "an agent step that reads outside content and then acts needs hitl or approve before the action" — but the action here is knowledge_add
… (46,675 more characters)
```

Answer:

```text
(none)
```

Result:

```text

```

### 3. `check_1` · tool · completed · 0.0 s

- Started 2026-11-26 19:48:37, ended 2026-11-26 19:48:38

Inputs:

```json
{
  "flow_text": "",
  "example_inputs": "topic: Berufung (Calling), Job Crafting und Arbeitswerte\nqueries: [\"calling career job open access full text\", \"job crafting calling frontiersin\", \"generational differences work values open access\"]\nfolder: quellen/berufung",
  "current_flow": ""
}
```

| Time | Tool | Arguments | Approval | Ran | Result |
|---|---|---|---|---|---|
| 2026-11-26 19:48:38 | `check_flow_draft` | {"flow_text": "", "example_inputs": "topic: Berufung (Calling), Job Crafting und Arbeitswerte\nqueries: [\"calling care… | not needed | yes | {"errors": 1, "warnings": 0, "report": "1 error(s), 0 warning(s):\n- error (answer): The answer is empty: there is no flow to check. Write the whole flow file this time. (A thinking model can use up the context, num_ctx, with its thinking before it writes a word: then think less, or give the agent a larger num_ctx.)", "answer": "", "flow": "", "task_files": [], "agent_files": [], "outline": [], "trial": "", "tool_notes": []} |

Result:

```json
{
  "errors": 1,
  "warnings": 0,
  "report": "1 error(s), 0 warning(s):\n- error (answer): The answer is empty: there is no flow to check. Write the whole flow file this time. (A thinking model can use up the context, num_ctx, with its thinking before it writes a word: then think less, or give the agent a larger num_ctx.)",
  "answer": "",
  "flow": "",
  "task_files": [],
  "agent_files": [],
  "outline": [],
  "trial": "",
  "tool_notes": []
}
```

### 4. `round_2` · condition · completed · 6 min 59 s

- Started 2026-11-26 19:48:38, ended 2026-11-26 19:55:37

Inputs:

```json
{
  "condition": true,
  "branch": "then"
}
```

### 5. `round_2.then.correction_1` · agent · completed · 4 min 32 s

- Started 2026-11-26 19:48:38, ended 2026-11-26 19:53:10

Inputs:

```json
{
  "request": "Ein Flow \"Collect sources\": frei lesbare, inhaltsstarke Artikel zu einem Thema finden, prüfen und nach meiner Auswahl in Knowledge aufnehmen.\n\nInputs: topic (das Thema), queries (list: Suchanfragen, eine pro Zeile), folder (Zielordner in knowledge/, Default \"quellen\").\n\nAblauf:\n1. Ein Loop über queries: websearch mit query und max_results 8.\n2. Ein Script fasst alle Treffer zusammen und entfernt doppelte URLs.\n3. Ein Loop über die Treffer: scrape_website mit url und max_chars 8000. on_error: collect, denn Paywalls und tote Links scheitern hier.\n4. Ein Script verbindet Treffer und gelesenen Text und sortiert aus, was gescheitert ist oder weniger als 2000 Zeichen hat (Abstract- und Landing-Pages).\n5. Ein Loop über die übrigen: ein Agent ohne Tools bewertet jeden Text zum Thema. Antwort als JSON: useful (true/false), kind (article, paper, landing, other), title, reason (ein Satz).\n6. Ein Review-Schritt zeigt mir eine Tabelle (Titel, URL, kind, reason) und ein Formularfeld keep vom Typ list, vorbelegt mit den URLs der nützlichen Quellen, eine pro Zeile. Ich lösche, was ich nicht will.\n7. Ein Loop über keep: knowledge_add mit source = URL und folder = inputs.folder, approve: true (der Review davor zeigt, was aufgenommen wird).",
  "current_flow": "",
  "flow_name": "",
  "draft": "",
  "problems": "1 error(s), 0 warning(s):\n- error (answer): The answer is empty: there is no flow to check. Write the whole flow file this time. (A thinking model can use up the context, num_ctx, with its thinking before it writes a word: then think less, or give the agent a larger num_ctx.)",
  "building_blocks": "Agents of this project (agent_id):\n- code_review_agent (model gemma4:12b; 1 tool(s); context 32,768 tokens)\n- data_extractor (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)\n- document_designer (model gemma4:12b; 7 tool(s); context 32,768 tokens)\n- email_manager (model gemma4:12b; 12 tool(s); context 32,768 tokens)\n- letter_writer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)\n- proofreader (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)\n- tabular_file_agent (model gemma4:12b; 1 tool(s); context 32,768 tokens)\n- tabular_file_sub_agent (model gemma4:12b; 5 tool(s); context 32,768 tokens)\n- text_summarizer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens; thinking off)\n- trip_planner (model gemma4:12b; 5 tool(s); context 32,768 tokens)\n- vaf_default (model gemma4:12b; 29 tool(s); context 32,768 tokens)\n- vaf_image_analyzer (model gemma4:12b; no tools: text in, text out; context 32,768 tokens)\n- vaf_knowledge_analyzer (model gemma4:12b; 8 tool(s); context 32,768 tokens; thinking medium)\n- vaf_max (model gemma4:12b; 1 tool(s); context 32,768 tokens)\n- vaf_session_summarizer (model gemma4:12b; 2 tool(s); context 32,768 tokens)\n- vaf_slim (model gemma4:12b; 8 tool(s); context 32,768 tokens)\
… (16,474 more characters)
```

- Agent: model `qwen3.8:27b`, agent `vaf_builder`, task `vaf_correct_flow`, 1 model call(s), 15,625 tokens in, 5,150 out, session `flow-vaf_build_flow-a1daffb8`
- Speed: prefill 298 tokens/s (52.4 s), generation 23.4 tokens/s (220.0 s)
- Options: {"num_ctx": 65536}

Instruction (as the agent got it, after the system prompt):

```text
You wrote this flow for the request below. The flow check finds problems in it.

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


<draft>
<external_data input="draft">

</external_data>
</draft>

<problems>
<external_data input="problems">
1 error(s), 0 warning(s):
- error (answer): The answer is empty: there is no flow to check. Write the whole flow file this time. (A thinking model can use up the context, num_ctx, with its thinking before it writes a word: then think less, or give the agent a larger num_ctx.)
</external_data>
</problems>

What this project has (agents, tasks, flows, tools with their argument and field names):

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
-
… (15,150 more characters)
```

Thinking:

````text
The draft is empty, and I have to write the complete flow. Let me design it:

Flow "Collect sources" (collect_quellen):
- Inputs: topic (text), queries (list), folder (text, default "quellen")
- Steps:
  1. Loop over queries: websearch, max_results 8. Result: list of {results: [...]}.
  2. Script: dedupe by URL.
  3. Loop over unique results: scrape_website url, max_chars 8000, on_error: collect.
  4. Script: join, filter by len >= 2000 and success.
  5. Loop over the survivors: agent (data_extractor, no tools, thinking off) with a new task evaluate_source(topic, text) -> {useful, kind, title, reason}.
  6. hitl: table, form keep is list, default URLs of useful ones.
  7. Loop over keep: knowledge_add source=url, folder=inputs.folder, approve: true.

The agent step needs a task: no existing task fits ("evaluate each text against the topic" — no such task). New task: evaluate_source with variables topic, url?, text. Actually title can come from search results. Pass url for reference. Task: evaluate_source(topic, url, text) -> {useful: bool, kind: enum [article, paper, landing, other], title: string, reason: string}.

Agent: data_extractor fits (no tools, thinking off, gemma4:12b). Good.

Script 2: dedupe:

```python
def dedupe(passes):
    seen = {}
    for p in passes:
        for r in p.get("results", []):
            u = r.get("url")
            if u and u not in seen:
                seen[u] = r
    return list(seen.values())
```

The loop's result is a list (one element p
… (11,049 more characters)
````

Answer:

`````text
Der Draft war leer, daher kommt der komplette Flow neu. Er nutzt den vorhandenen Agenten `data_extractor` (ohne Tools, Thinking aus) und braucht genau eine neue Task `evaluate_source`.

**So läuft der Flow:** Er fragt nach Thema, Suchanfragen und Zielordner (Default `quellen`), sucht alle Queries (8 Treffer je), dedupliziert per Script, liest die Treffer einzeln (Paywalls/tote Links landen per `on_error: collect` im Ergebnis statt den Lauf zu sprengen), filtert per Script alles unter 2000 Zeichen, bewertet den Rest Text für Text, zeigt dir die Tabelle mit vorbelegter keep-Liste (URLs der nützlichen Quellen, eine pro Zeile) und nimmt danach nur deine Auswahl in Knowledge auf (`approve: true`, der Review davor ist die Freigabe).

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
        default: "{{ steps.evaluate | selectattr('useful') | map(attribute='url') | 
… (3,439 more characters)
`````

Result:

`````text
Der Draft war leer, daher kommt der komplette Flow neu. Er nutzt den vorhandenen Agenten `data_extractor` (ohne Tools, Thinking aus) und braucht genau eine neue Task `evaluate_source`.

**So läuft der Flow:** Er fragt nach Thema, Suchanfragen und Zielordner (Default `quellen`), sucht alle Queries (8 Treffer je), dedupliziert per Script, liest die Treffer einzeln (Paywalls/tote Links landen per `on_error: collect` im Ergebnis statt den Lauf zu sprengen), filtert per Script alles unter 2000 Zeichen, bewertet den Rest Text für Text, zeigt dir die Tabelle mit vorbelegter keep-Liste (URLs der nützlichen Quellen, eine pro Zeile) und nimmt danach nur deine Auswahl in Knowledge auf (`approve: true`, der Review davor ist die Freigabe).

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
        default: "{{ steps.evaluate | selectattr('useful') | map(attribute='url') | 
… (3,439 more characters)
`````

### 6. `round_2.then.check_2` · tool · completed · 0.2 s

- Started 2026-11-26 19:53:10, ended 2026-11-26 19:53:11

Inputs:

`````json
{
  "flow_text": "Der Draft war leer, daher kommt der komplette Flow neu. Er nutzt den vorhandenen Agenten `data_extractor` (ohne Tools, Thinking aus) und braucht genau eine neue Task `evaluate_source`.\n\n**So läuft der Flow:** Er fragt nach Thema, Suchanfragen und Zielordner (Default `quellen`), sucht alle Queries (8 Treffer je), dedupliziert per Script, liest die Treffer einzeln (Paywalls/tote Links landen per `on_error: collect` im Ergebnis statt den Lauf zu sprengen), filtert per Script alles unter 2000 Zeichen, bewertet den Rest Text für Text, zeigt dir die Tabelle mit vorbelegter keep-Liste (URLs der nützlichen Quellen, eine pro Zeile) und nimmt danach nur deine Auswahl in Knowledge auf (`approve: true`, der Review davor ist die Freigabe).\n\n````markdown\n---\nname: Collect sources\ndescription: >-\n  Sucht frei lesbare, inhaltsstarke Artikel zu einem Thema, bewertet sie mit\n  einem Agenten, wartet auf die Auswahl der Person und nimmt die gewählten\n  Quellen in die Knowledge Base auf.\ninputs:\n  - name: topic\n    type: text\n    label: Thema\n    description: Wofür die Quellen passen sollen\n  - name: queries\n    type: list\n    label: Suchanfragen (eine pro Zeile)\n  - name: folder\n    type: text\n    label: Zielordner in knowledge/\n    default: quellen\noutput: added\nsteps:\n  - id: search\n    type: loop\n    over: \"{{ inputs.queries }}\"\n    item_var: query\n    on_error: collect\n    steps:\n      - id: web\n        type: tool\n        tool: websearch\n        inputs:\n          query: \"{{ query }}\"\n          max_results: 8\n  - id: unique\n    type: script\n    execution_mode: python\n    script: dedupe_results\n    inputs:\n      passes: \"{{ steps.search }}\"\n  - id: scrape\n    type: loop\n    over: \"{{ steps.unique }}\"\n    item_var: item\n    concurrency: 2\n    on_error: collect\n    steps:\n      - id: read\n        type: tool\n        tool: scrape_website\n        inputs:\n          url: \"{{ item.url }}\"\n          max_chars: 8000\n  - id: collected\n    type: script\n    execution_mode: python\n    script: collect_texts\n    inputs:\n      results: \"{{ steps.scrape }}\"\n      urls: \"{{ steps.unique | map(attribute='url') | list }}\"\n  - id: evaluate\n    type: loop\n    over: \"{{ steps.collected }}\"\n    item_var: item\n    concurrency: 2\n    steps:\n      - id: judge\n        type: agent\n        agent_id: data_extractor\n        task_id: evaluate_source\n        inputs:\n          topic: \"{{ inputs.topic }}\"\n          url: \"{{ item.url }}\"\n          text: \"{{ item.text }}\"\n  - id: review\n    type: hitl\n    message: |\n      Quellen zu „{{ inputs.topic }}“:\n\n      | Titel | URL | Typ | Grund |\n      |---|---|---|---|\n      {% for s in steps.evaluate -%}\n      | {{ s.title }} | {{ s.url }} | {{ s.kind }} | {{ s.reason }} |\n      {% endfor %}\n      Lösche in der Liste unten die URLs, die du nicht in Knowledge aufnehmen willst.\n    form:\n      - name: keep\n        type: list\n    
… (3,978 more characters)
`````

| Time | Tool | Arguments | Approval | Ran | Result |
|---|---|---|---|---|---|
| 2026-11-26 19:53:10 | `check_flow_draft` | {"flow_text": "Der Draft war leer, daher kommt der komplette Flow neu. Er nutzt den vorhandenen Agenten `data_extractor… | not needed | yes | {"errors": 1, "warnings": 0, "report": "1 error(s), 0 warning(s):\n- error (step `review`, steps[5], message): 's.url': the items of steps.evaluate have no field 'url' (fields: useful, kind, title, reason).", "answer": "Der Draft war leer, daher kommt der komplette Flow neu. Er nutzt den vorhandenen Agenten `data_extractor` (ohne Tools, Thinking aus) und braucht genau eine neue Task `evaluate_source`.\n\n**So läuft der Flow:** Er fragt nach Thema, Suchanfragen und Zielordner (Default `quellen`)… |

Result:

`````json
{
  "errors": 1,
  "warnings": 0,
  "report": "1 error(s), 0 warning(s):\n- error (step `review`, steps[5], message): 's.url': the items of steps.evaluate have no field 'url' (fields: useful, kind, title, reason).",
  "answer": "Der Draft war leer, daher kommt der komplette Flow neu. Er nutzt den vorhandenen Agenten `data_extractor` (ohne Tools, Thinking aus) und braucht genau eine neue Task `evaluate_source`.\n\n**So läuft der Flow:** Er fragt nach Thema, Suchanfragen und Zielordner (Default `quellen`), sucht alle Queries (8 Treffer je), dedupliziert per Script, liest die Treffer einzeln (Paywalls/tote Links landen per `on_error: collect` im Ergebnis statt den Lauf zu sprengen), filtert per Script alles unter 2000 Zeichen, bewertet den Rest Text für Text, zeigt dir die Tabelle mit vorbelegter keep-Liste (URLs der nützlichen Quellen, eine pro Zeile) und nimmt danach nur deine Auswahl in Knowledge auf (`approve: true`, der Review davor ist die Freigabe).\n\n````markdown\n---\nname: Collect sources\ndescription: >-\n  Sucht frei lesbare, inhaltsstarke Artikel zu einem Thema, bewertet sie mit\n  einem Agenten, wartet auf die Auswahl der Person und nimmt die gewählten\n  Quellen in die Knowledge Base auf.\ninputs:\n  - name: topic\n    type: text\n    label: Thema\n    description: Wofür die Quellen passen sollen\n  - name: queries\n    type: list\n    label: Suchanfragen (eine pro Zeile)\n  - name: folder\n    type: text\n    label: Zielordner in knowledge/\n    default: quellen\noutput: added\nsteps:\n  - id: search\n    type: loop\n    over: \"{{ inputs.queries }}\"\n    item_var: query\n    on_error: collect\n    steps:\n      - id: web\n        type: tool\n        tool: websearch\n        inputs:\n          query: \"{{ query }}\"\n          max_results: 8\n  - id: unique\n    type: script\n    execution_mode: python\n    script: dedupe_results\n    inputs:\n      passes: \"{{ steps.search }}\"\n  - id: scrape\n    type: loop\n    over: \"{{ steps.unique }}\"\n    item_var: item\n    concurrency: 2\n    on_error: collect\n    steps:\n      - id: read\n        type: tool\n        tool: scrape_website\n        inputs:\n          url: \"{{ item.url }}\"\n          max_chars: 8000\n  - id: collected\n    type: script\n    execution_mode: python\n    script: collect_texts\n    inputs:\n      results: \"{{ steps.scrape }}\"\n      urls: \"{{ steps.unique | map(attribute='url') | list }}\"\n  - id: evaluate\n    type: loop\n    over: \"{{ steps.collected }}\"\n    item_var: item\n    concurrency: 2\n    steps:\n      - id: judge\n        type: agent\n        agent_id: data_extractor\n        task_id: evaluate_source\n        inputs:\n          topic: \"{{ inputs.topic }}\"\n          url: \"{{ item.url }}\"\n          text: \"{{ item.text }}\"\n  - id: review\n    type: hitl\n    message: |\n      Quellen zu „{{ inputs.topic }}“:\n\n      | Titel | URL | Typ | Grund |\n      |---|---|---|---|\n      {% for s in steps.evaluate -%}\n      | {{ s.title }} 
… (10,872 more characters)
`````

### 7. `round_2.then.round_3` · condition · completed · 2 min 26 s

- Started 2026-11-26 19:53:11, ended 2026-11-26 19:55:37

Inputs:

```json
{
  "condition": true,
  "branch": "then"
}
```

### 8. `round_2.then.round_3.then.correction_2` · agent · completed · 2 min 18 s

- Started 2026-11-26 19:53:11, ended 2026-11-26 19:55:29

Inputs:

`````json
{
  "request": "Ein Flow \"Collect sources\": frei lesbare, inhaltsstarke Artikel zu einem Thema finden, prüfen und nach meiner Auswahl in Knowledge aufnehmen.\n\nInputs: topic (das Thema), queries (list: Suchanfragen, eine pro Zeile), folder (Zielordner in knowledge/, Default \"quellen\").\n\nAblauf:\n1. Ein Loop über queries: websearch mit query und max_results 8.\n2. Ein Script fasst alle Treffer zusammen und entfernt doppelte URLs.\n3. Ein Loop über die Treffer: scrape_website mit url und max_chars 8000. on_error: collect, denn Paywalls und tote Links scheitern hier.\n4. Ein Script verbindet Treffer und gelesenen Text und sortiert aus, was gescheitert ist oder weniger als 2000 Zeichen hat (Abstract- und Landing-Pages).\n5. Ein Loop über die übrigen: ein Agent ohne Tools bewertet jeden Text zum Thema. Antwort als JSON: useful (true/false), kind (article, paper, landing, other), title, reason (ein Satz).\n6. Ein Review-Schritt zeigt mir eine Tabelle (Titel, URL, kind, reason) und ein Formularfeld keep vom Typ list, vorbelegt mit den URLs der nützlichen Quellen, eine pro Zeile. Ich lösche, was ich nicht will.\n7. Ein Loop über keep: knowledge_add mit source = URL und folder = inputs.folder, approve: true (der Review davor zeigt, was aufgenommen wird).",
  "current_flow": "",
  "flow_name": "",
  "draft": "Der Draft war leer, daher kommt der komplette Flow neu. Er nutzt den vorhandenen Agenten `data_extractor` (ohne Tools, Thinking aus) und braucht genau eine neue Task `evaluate_source`.\n\n**So läuft der Flow:** Er fragt nach Thema, Suchanfragen und Zielordner (Default `quellen`), sucht alle Queries (8 Treffer je), dedupliziert per Script, liest die Treffer einzeln (Paywalls/tote Links landen per `on_error: collect` im Ergebnis statt den Lauf zu sprengen), filtert per Script alles unter 2000 Zeichen, bewertet den Rest Text für Text, zeigt dir die Tabelle mit vorbelegter keep-Liste (URLs der nützlichen Quellen, eine pro Zeile) und nimmt danach nur deine Auswahl in Knowledge auf (`approve: true`, der Review davor ist die Freigabe).\n\n````markdown\n---\nname: Collect sources\ndescription: >-\n  Sucht frei lesbare, inhaltsstarke Artikel zu einem Thema, bewertet sie mit\n  einem Agenten, wartet auf die Auswahl der Person und nimmt die gewählten\n  Quellen in die Knowledge Base auf.\ninputs:\n  - name: topic\n    type: text\n    label: Thema\n    description: Wofür die Quellen passen sollen\n  - name: queries\n    type: list\n    label: Suchanfragen (eine pro Zeile)\n  - name: folder\n    type: text\n    label: Zielordner in knowledge/\n    default: quellen\noutput: added\nsteps:\n  - id: search\n    type: loop\n    over: \"{{ inputs.queries }}\"\n    item_var: query\n    on_error: collect\n    steps:\n      - id: web\n        type: tool\n        tool: websearch\n        inputs:\n          query: \"{{ query }}\"\n          max_results: 8\n  - id: unique\n    type: script\n    execution_mode: python\n    script: dedupe_results\n    inputs:\n      pass
… (23,043 more characters)
`````

- Agent: model `qwen3.8:27b`, agent `vaf_builder`, task `vaf_correct_flow`, 1 model call(s), 17,375 tokens in, 2,228 out, session `flow-vaf_build_flow-a1daffb8`
- Speed: prefill 296 tokens/s (58.7 s), generation 27.9 tokens/s (79.8 s)
- Options: {"num_ctx": 65536}

Instruction (as the agent got it, after the system prompt):

`````text
You wrote this flow for the request below. The flow check finds problems in it.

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


<draft>
<external_data input="draft">
Der Draft war leer, daher kommt der komplette Flow neu. Er nutzt den vorhandenen Agenten `data_extractor` (ohne Tools, Thinking aus) und braucht genau eine neue Task `evaluate_source`.

**So läuft der Flow:** Er fragt nach Thema, Suchanfragen und Zielordner (Default `quellen`), sucht alle Queries (8 Treffer je), dedupliziert per Script, liest die Treffer einzeln (Paywalls/tote Links landen per `on_error: collect` im Ergebnis statt den Lauf zu sprengen), filtert per Script alles unter 2000 Zeichen, bewertet den Rest Text für Text, zeigt dir die Tabelle mit vorbelegter keep-Liste (URLs der nützlichen Quellen, eine pro Zeile) und nimmt danach nur deine Auswahl in Knowledge auf (`approve: true`, der Review davor ist die Freigabe).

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
5. **evaluate**: ein Agent (ohne Tools) bewertet jeden Text zum Thema: `useful`, `kind`, `title`, `reason`.
6. **review**: Tabelle aller Quellen; die keep-Liste ist vorbelegt mit den URLs der nützlichen — die Person streicht, was sie nicht will.
7. **added**: knowledge_add je gewählter URL in den Zielordner; der Rev
… (21,478 more characters)
`````

Thinking:

````text
The error: In the review step, `s.url` doesn't exist on the items of `steps.evaluate` — because the task's output schema is only {useful, kind, title, reason} and doesn't include url. We need to add `url` to the task's output schema and the prompt (so that the agent can also copy over the URL). Actually, since we're passing url as input, the model can echo it back. Add url to the task's output schema and include it in the required fields as well. That will give steps.evaluate a url field.

As an alternative, we could zip with steps.collected, but the simplest thing is: add url to the task's output_schema and prompt (mention that it echoes the URL back unchanged).

Let me rewrite the review's default: `selectattr('useful')` — selectattr on a boolean attribute works in Jinja (selectattr with a test; `selectattr('useful')` uses truthy). Actually, `selectattr('useful')` selects items whose attribute is truthy — that's fine.

Change only the task file and add url. Update the task's prompt: instruct it to also return url unchanged. Add url: string to the schema, and include it in required.

Everything else in the flow stays the same.

Note the instruction: don't call check_flow_draft. Answer with the complete flow in one block and the task in a separate block.

Let me write the corrected task:

```
---
name: evaluate_source
description: ...
input_variables: [topic, url, text]
output_format: json
output_schema:
  type: object
  properties:
    useful: boolean
    kind: enum
    titl
… (505 more characters)
````

Answer:

`````text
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

… (3,151 more characters)
`````

Result:

`````text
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

… (3,151 more characters)
`````

### 9. `round_2.then.round_3.then.check_3` · tool · completed · 7.5 s

- Started 2026-11-26 19:55:29, ended 2026-11-26 19:55:37

Inputs:

`````json
{
  "flow_text": "Der Fehler liegt an der Task: Das Output-Schema hat kein `url`-Feld, aber der Review-Schritt zeigt `s.url`. Ich lege `url` ins Schema und in die Anleitung (der Agent trägt die übergebene URL unverändert ein) – dann hat `steps.evaluate` das Feld, und der Flow bleibt unverändert.\n\n````markdown\n---\nname: Collect sources\ndescription: >-\n  Sucht frei lesbare, inhaltsstarke Artikel zu einem Thema, bewertet sie mit\n  einem Agenten, wartet auf die Auswahl der Person und nimmt die gewählten\n  Quellen in die Knowledge Base auf.\ninputs:\n  - name: topic\n    type: text\n    label: Thema\n    description: Wofür die Quellen passen sollen\n  - name: queries\n    type: list\n    label: Suchanfragen (eine pro Zeile)\n  - name: folder\n    type: text\n    label: Zielordner in knowledge/\n    default: quellen\noutput: added\nsteps:\n  - id: search\n    type: loop\n    over: \"{{ inputs.queries }}\"\n    item_var: query\n    on_error: collect\n    steps:\n      - id: web\n        type: tool\n        tool: websearch\n        inputs:\n          query: \"{{ query }}\"\n          max_results: 8\n  - id: unique\n    type: script\n    execution_mode: python\n    script: dedupe_results\n    inputs:\n      passes: \"{{ steps.search }}\"\n  - id: scrape\n    type: loop\n    over: \"{{ steps.unique }}\"\n    item_var: item\n    concurrency: 2\n    on_error: collect\n    steps:\n      - id: read\n        type: tool\n        tool: scrape_website\n        inputs:\n          url: \"{{ item.url }}\"\n          max_chars: 8000\n  - id: collected\n    type: script\n    execution_mode: python\n    script: collect_texts\n    inputs:\n      results: \"{{ steps.scrape }}\"\n      urls: \"{{ steps.unique | map(attribute='url') | list }}\"\n  - id: evaluate\n    type: loop\n    over: \"{{ steps.collected }}\"\n    item_var: item\n    concurrency: 2\n    steps:\n      - id: judge\n        type: agent\n        agent_id: data_extractor\n        task_id: evaluate_source\n        inputs:\n          topic: \"{{ inputs.topic }}\"\n          url: \"{{ item.url }}\"\n          text: \"{{ item.text }}\"\n  - id: review\n    type: hitl\n    message: |\n      Quellen zu „{{ inputs.topic }}“:\n\n      | Titel | URL | Typ | Grund |\n      |---|---|---|---|\n      {% for s in steps.evaluate -%}\n      | {{ s.title }} | {{ s.url }} | {{ s.kind }} | {{ s.reason }} |\n      {% endfor %}\n      Lösche in der Liste unten die URLs, die du nicht in Knowledge aufnehmen willst.\n    form:\n      - name: keep\n        type: list\n        label: Zu behaltende URLs (eine pro Zeile)\n        default: \"{{ steps.evaluate | selectattr('useful') | map(attribute='url') | list }}\"\n  - id: added\n    type: loop\n    over: \"{{ steps.review.keep }}\"\n    item_var: url\n    steps:\n      - id: add\n        type: tool\n        tool: knowledge_add\n        approve: true\n        inputs:\n          source: \"{{ url }}\"\n          folder: \"{{ inputs.folder }}\"\n---\n\n# Collect sources\n\n1. **
… (3,694 more characters)
`````

| Time | Tool | Arguments | Approval | Ran | Result |
|---|---|---|---|---|---|
| 2026-11-26 19:55:29 | `check_flow_draft` | {"flow_text": "Der Fehler liegt an der Task: Das Output-Schema hat kein `url`-Feld, aber der Review-Schritt zeigt `s.ur… | not needed | yes | {"errors": 1, "warnings": 0, "report": "1 error(s), 0 warning(s):\n- error (step `collected`): Trial run with the example inputs: step 'collected' failed: Script 'collect_texts' failed (exit status 1): ValueError: results (5) and urls (24) do not match (in collect_texts, line 19 of the code block)", "answer": "Der Fehler liegt an der Task: Das Output-Schema hat kein `url`-Feld, aber der Review-Schritt zeigt `s.url`. Ich lege `url` ins Schema und in die Anleitung (der Agent trägt die übergebene … |

Result:

`````json
{
  "errors": 1,
  "warnings": 0,
  "report": "1 error(s), 0 warning(s):\n- error (step `collected`): Trial run with the example inputs: step 'collected' failed: Script 'collect_texts' failed (exit status 1): ValueError: results (5) and urls (24) do not match (in collect_texts, line 19 of the code block)",
  "answer": "Der Fehler liegt an der Task: Das Output-Schema hat kein `url`-Feld, aber der Review-Schritt zeigt `s.url`. Ich lege `url` ins Schema und in die Anleitung (der Agent trägt die übergebene URL unverändert ein) – dann hat `steps.evaluate` das Feld, und der Flow bleibt unverändert.\n\n````markdown\n---\nname: Collect sources\ndescription: >-\n  Sucht frei lesbare, inhaltsstarke Artikel zu einem Thema, bewertet sie mit\n  einem Agenten, wartet auf die Auswahl der Person und nimmt die gewählten\n  Quellen in die Knowledge Base auf.\ninputs:\n  - name: topic\n    type: text\n    label: Thema\n    description: Wofür die Quellen passen sollen\n  - name: queries\n    type: list\n    label: Suchanfragen (eine pro Zeile)\n  - name: folder\n    type: text\n    label: Zielordner in knowledge/\n    default: quellen\noutput: added\nsteps:\n  - id: search\n    type: loop\n    over: \"{{ inputs.queries }}\"\n    item_var: query\n    on_error: collect\n    steps:\n      - id: web\n        type: tool\n        tool: websearch\n        inputs:\n          query: \"{{ query }}\"\n          max_results: 8\n  - id: unique\n    type: script\n    execution_mode: python\n    script: dedupe_results\n    inputs:\n      passes: \"{{ steps.search }}\"\n  - id: scrape\n    type: loop\n    over: \"{{ steps.unique }}\"\n    item_var: item\n    concurrency: 2\n    on_error: collect\n    steps:\n      - id: read\n        type: tool\n        tool: scrape_website\n        inputs:\n          url: \"{{ item.url }}\"\n          max_chars: 8000\n  - id: collected\n    type: script\n    execution_mode: python\n    script: collect_texts\n    inputs:\n      results: \"{{ steps.scrape }}\"\n      urls: \"{{ steps.unique | map(attribute='url') | list }}\"\n  - id: evaluate\n    type: loop\n    over: \"{{ steps.collected }}\"\n    item_var: item\n    concurrency: 2\n    steps:\n      - id: judge\n        type: agent\n        agent_id: data_extractor\n        task_id: evaluate_source\n        inputs:\n          topic: \"{{ inputs.topic }}\"\n          url: \"{{ item.url }}\"\n          text: \"{{ item.text }}\"\n  - id: review\n    type: hitl\n    message: |\n      Quellen zu „{{ inputs.topic }}“:\n\n      | Titel | URL | Typ | Grund |\n      |---|---|---|---|\n      {% for s in steps.evaluate -%}\n      | {{ s.title }} | {{ s.url }} | {{ s.kind }} | {{ s.reason }} |\n      {% endfor %}\n      Lösche in der Liste unten die URLs, die du nicht in Knowledge aufnehmen willst.\n    form:\n      - name: keep\n        type: list\n        label: Zu behaltende URLs (eine pro Zeile)\n        default: \"{{ steps.evaluate | selectattr('useful') | map(attribute='url') | list }}\"\n  - id: added
… (11,048 more characters)
`````

### 10. `review` · condition · completed · 0.0 s

- Started 2026-11-26 19:55:37, ended 2026-11-26 19:55:37

Inputs:

```json
{
  "condition": false,
  "branch": "else"
}
```

### 11. `result` · script · completed · 0.0 s

- Started 2026-11-26 19:55:37, ended 2026-11-26 19:55:37

Inputs:

`````json
{
  "check": {
    "errors": 1,
    "warnings": 0,
    "report": "1 error(s), 0 warning(s):\n- error (step `collected`): Trial run with the example inputs: step 'collected' failed: Script 'collect_texts' failed (exit status 1): ValueError: results (5) and urls (24) do not match (in collect_texts, line 19 of the code block)",
    "answer": "Der Fehler liegt an der Task: Das Output-Schema hat kein `url`-Feld, aber der Review-Schritt zeigt `s.url`. Ich lege `url` ins Schema und in die Anleitung (der Agent trägt die übergebene URL unverändert ein) – dann hat `steps.evaluate` das Feld, und der Flow bleibt unverändert.\n\n````markdown\n---\nname: Collect sources\ndescription: >-\n  Sucht frei lesbare, inhaltsstarke Artikel zu einem Thema, bewertet sie mit\n  einem Agenten, wartet auf die Auswahl der Person und nimmt die gewählten\n  Quellen in die Knowledge Base auf.\ninputs:\n  - name: topic\n    type: text\n    label: Thema\n    description: Wofür die Quellen passen sollen\n  - name: queries\n    type: list\n    label: Suchanfragen (eine pro Zeile)\n  - name: folder\n    type: text\n    label: Zielordner in knowledge/\n    default: quellen\noutput: added\nsteps:\n  - id: search\n    type: loop\n    over: \"{{ inputs.queries }}\"\n    item_var: query\n    on_error: collect\n    steps:\n      - id: web\n        type: tool\n        tool: websearch\n        inputs:\n          query: \"{{ query }}\"\n          max_results: 8\n  - id: unique\n    type: script\n    execution_mode: python\n    script: dedupe_results\n    inputs:\n      passes: \"{{ steps.search }}\"\n  - id: scrape\n    type: loop\n    over: \"{{ steps.unique }}\"\n    item_var: item\n    concurrency: 2\n    on_error: collect\n    steps:\n      - id: read\n        type: tool\n        tool: scrape_website\n        inputs:\n          url: \"{{ item.url }}\"\n          max_chars: 8000\n  - id: collected\n    type: script\n    execution_mode: python\n    script: collect_texts\n    inputs:\n      results: \"{{ steps.scrape }}\"\n      urls: \"{{ steps.unique | map(attribute='url') | list }}\"\n  - id: evaluate\n    type: loop\n    over: \"{{ steps.collected }}\"\n    item_var: item\n    concurrency: 2\n    steps:\n      - id: judge\n        type: agent\n        agent_id: data_extractor\n        task_id: evaluate_source\n        inputs:\n          topic: \"{{ inputs.topic }}\"\n          url: \"{{ item.url }}\"\n          text: \"{{ item.text }}\"\n  - id: review\n    type: hitl\n    message: |\n      Quellen zu „{{ inputs.topic }}“:\n\n      | Titel | URL | Typ | Grund |\n      |---|---|---|---|\n      {% for s in steps.evaluate -%}\n      | {{ s.title }} | {{ s.url }} | {{ s.kind }} | {{ s.reason }} |\n      {% endfor %}\n      Lösche in der Liste unten die URLs, die du nicht in Knowledge aufnehmen willst.\n    form:\n      - name: keep\n        type: list\n        label: Zu behaltende URLs (eine pro Zeile)\n        default: \"{{ steps.evaluate | selectattr('useful') | map(attribute='url') | lis
… (11,139 more characters)
`````

Result:

`````text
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
5. **evalu
… (5,314 more characters)
`````

## Result

From: `result`

`````text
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

After two corrections the check still finds 1 error(s); fix them in the editor:

```text
1 error(s), 0 warning(s):
- error (step `collected`): Trial run with the example inputs: step 'collected' failed: Script 'collect_texts' failed (exit status 1): ValueError: results (5) and urls (24) do not match (in collect_texts, line 19 of the code block)
```

Trial run with the example inputs: ran for real: websearch × 3, script dedupe_results, scrape_website × 5, script collect_texts; loops on their first 2 items (5 where on_error keeps failures).

**Before you save: the design**

What the flow does, step by step:

- `search`: repeats for each item of {{ inputs.queries }}
  - `web`: tool `websearch`, no model
- `unique`: script `dedupe_results`, no model
- `scrape`: repeats for each item of {{ steps.unique }}
  - `read`: tool `scrape_website`, no model
- `collected`: script `collect_texts`, no model
- `evaluate`: repeats for each item of {{ steps.collected }}
  - `judge`: model: agent `data_extractor` (gemma4:12b, thinking off, no tools), task `evaluate_source`
- `review`: a person reviews (keep)
- `added`: repeats for each item of {{ steps.review.keep }}
  - `add`: tool `knowledge_add`, no model, runs without asking (approve: true)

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
