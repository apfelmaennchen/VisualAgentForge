Ich schreibe den Flow mit zwei neuen Aufgaben und wiederverwendeten textbasierten Agents.

```markdown
---
name: Besprechungsaufgaben sammeln und Mail-Entwürfe
description: Zieht aus einem (ggf. langen) Transkript Aufgaben (Wer, Was, Bis wann), deduped sie, zeigt sie zur Korrektur und erstellt pro Person Mail-Entwürfe. Sendet nichts.
inputs:
  - name: file
    type: file
    label: Transkript-Datei
    description: "Textdatei im Arbeitsordner"
output: ueberblick
steps:
  - id: lesen
    type: tool
    tool: read_file
    inputs:
      file_path: "{{ inputs.file }}"
  - id: split
    type: tool
    tool: split_text
    inputs:
      text: "{{ steps.lesen }}"
  - id: extrahieren
    type: loop
    over: "{{ steps.split.parts }}"
    item_var: part
    concurrency: 2
    on_error: collect
    steps:
      - id: teil
        type: agent
        agent_id: data_extractor
        task_id: extract_aufgaben
        inputs:
          text: "{{ part.text }}"
  - id: entduplikat
    type: script
    script: dedupe
    execution_mode: python
    inputs:
      items: "{{ steps.extrahieren }}"
  - id: review_format
    type: script
    script: format_review
    execution_mode: python
    inputs:
      tasks: "{{ steps.entduplikat.tasks }}"
  - id: review
    type: hitl
    message: "Prüfe die Aufgabenliste. Korrigiere Verantwortliche und Termine, lösche Einträge – die Liste unten ist die freigegebene Fassung. Aufgaben ohne Verantwortlichen bleiben in 'offen'."
    form:
      - name: liste
        type: textarea
        default: "{{ steps.review_format }}"
  - id: parse
    type: agent
    agent_id: data_extractor
    task_id: parse_aufgaben
    inputs:
      liste_text: "{{ steps.review.liste }}"
  - id: gruppieren
    type: script
    script: group_by_person
    execution_mode: python
    inputs:
      tasks: "{{ steps.parse.tasks }}"
  - id: mails
    type: loop
    over: "{{ steps.gruppieren.per_person }}"
    item_var: person
    concurrency: 2
    on_error: collect
    steps:
      - id: mail
        type: agent
        agent_id: letter_writer
        task_id: draft_person_mail
        inputs:
          person: "{{ person.name }}"
          tasks: "{{ person.tasks }}"
  - id: ueberblick
    type: script
    script: overview
    execution_mode: python
    inputs:
      per_person: "{{ steps.gruppieren.per_person }}"
      offene: "{{ steps.gruppieren.offene }}"
      drafts: "{{ steps.mails }}"
---
# Besprechungsaufgaben sammeln und Mail-Entwürfe

Liest das Transkript, splittet es, extrahiert Aufgaben pro Abschnitt (Wer/Was/Bis wann), führt sie zusammen und dedupliziert sie. Nach deiner Korrektur in der Prüfungsliste entsteht pro Person ein Mail-Entwurf (nur Entwurf, nichts wird gesendet). Am Ende: Überblick über Aufgaben pro Person, die offenen und die Entwürfe.

```python
def dedupe(items):
    seen = set()
    out = []
    for item in items or []:
        tasks = item.get("tasks", []) if isinstance(item, dict) else []
        for t in tasks:
            if not isinstance(t, dict):
                continue
            owner = (t.get("owner") or "").strip()
            task = (t.get("task") or "").strip()
            if not task:
                continue
            key = (owner.lower(), " ".join(task.lower().split()))
            if key in seen:
                continue
            seen.add(key)
            out.append({"owner": owner, "task": task, "due": (t.get("due") or "").strip()})
    return {"tasks": out}

def format_review(tasks):
    lines = []
    for i, t in enumerate(tasks or [], 1):
        owner = t.get("owner") or "offen"
        due = t.get("due")
        line = f"{i}. {owner} — {t.get('task','')}"
        if due:
            line += f" — bis {due}"
        lines.append(line)
    return "\n".join(lines) if lines else "(keine Aufgaben gefunden)"

def group_by_person(tasks):
    per_person = {}
    offene = []
    for t in tasks or []:
        owner = (t.get("owner") or "").strip()
        entry = {"task": t.get("task", ""), "due": t.get("due", "")}
        if not owner:
            offene.append(entry)
            continue
        per_person.setdefault(owner, []).append(entry)
    per_person_list = [{"name": name, "tasks": ts} for name, ts in per_person.items()]
    return {"per_person": per_person_list, "offene": offene}

def overview(per_person, offene, drafts):
    lines = ["# Überblick: Besprechungsaufgaben", "", "## Aufgaben pro Person"]
    for i, person in enumerate(per_person or []):
        lines.append(f"### {person['name']} ({len(person['tasks'])})")
        for t in person["tasks"]:
            due = f" — bis {t['due']}" if t.get("due") else ""
            lines.append(f"- {t['task']}{due}")
        draft = drafts[i] if i < len(drafts or []) else None
        text = draft if isinstance(draft, str) else (draft.get("body", str(draft)) if isinstance(draft, dict) else str(draft))
        lines.append("")
        lines.append("Entwurf:")
        lines.append(text)
        lines.append("")
    lines.append("## Offen (ohne Verantwortlichen)")
    if offene:
        for t in offene:
            due = f" — bis {t['due']}" if t.get("due") else ""
            lines.append(f"- {t['task']}{due}")
    else:
        lines.append("(keine)")
    lines.append("")
    total = sum(len(p["tasks"]) for p in (per_person or [])) + len(offene or [])
    lines.append(f"Gesamt: {total} Aufgaben ({len(per_person or [])} Personen, {len(offene or [])} offen). Es wurde nichts gesendet.")
    return "\n".join(lines)
```
```

```markdown
---
name: extract_aufgaben
description: "Zieht aus einem Transkript-Abschnitt die Aufgaben heraus: wer, was, bis wann."
input_variables: [text]
output_format: json
output_schema:
  type: object
  properties:
    tasks:
      type: array
      description: Aufgaben in diesem Abschnitt
      items:
        type: object
        properties:
          owner:
            type: string
            description: "Name der verantwortlichen Person, leer wenn unklar"
          task:
            type: string
            description: Was zu tun ist
          due:
            type: string
            description: Termin (z.B. YYYY-MM-DD) oder leer
        required: [task]
  required: [tasks]
---
Extrahiere aus dem Text unten jede Aufgabe. Gib pro Aufgabe Ausführende Person (leer wenn nicht genannt), was zu tun ist, und den Termin (leer wenn nicht genannt). Keine Aufgaben erfinden; nur was im Text steht.

Der Text:
{{ text }}
```

```markdown
---
name: parse_aufgaben
description: Wandelt eine (vom Menschen korrigierte) Aufgabenliste in strukturierte Aufgaben um.
input_variables: [liste_text]
output_format: json
output_schema:
  type: object
  properties:
    tasks:
      type: array
      items:
        type: object
        properties:
          owner:
            type: string
            description: Name der verantwortlichen Person, leer wenn offen
          task:
            type: string
            description: Was zu tun ist
          due:
            type: string
            description: Termin oder leer
        required: [task]
  required: [tasks]
---
Die Liste unten ist eine vom Menschen korrigierte Aufgabenliste (eine Zeile je Aufgabe, z.B. "1. Anna — Angebot schicken — bis 2025-06-01"). Wandle jede Zeile in eine Aufgabe um (owner, task, due). Zeilen ohne Verantwortlichen: owner leer. Nichts hinzufügen, nichts weglassen.

Die Liste:
{{ liste_text }}
```

```markdown
---
name: draft_person_mail
description: Kurzer Mail-Entwurf mit genau den freigegebenen Aufgaben einer Person.
input_variables: [person, tasks]
output_format: text
---
Schreibe einen kurzen Mail-Entwurf an {{ person }} mit genau den folgenden Aufgaben (keine Aufgaben hinzufügen oder weglassen):

{{ tasks }}

Format: Betreffzeile "Aufgaben aus Besprechung", darunter Anrede, 2-4 Sätze mit der Aufgabe-Liste, Abschied. Kein Versand, nur Entwurf.
```