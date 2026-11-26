So ist der Flow aufgebaut:

1. **Lesen & aufteilen:** Das Transkript wird eingelesen und per Skript in Abschnitte von ~3000 Wörtern geschnitten.
2. **Extrahieren:** Eine Schleife (parallel 2) lässt `data_extractor` aus jedem Abschnitt wer/was/bis-wann ziehen.
3. **Bündeln:** Nur bei mehr als einem Abschnitt dedupliziert `task_merger` (neuer Agent, Thinking an), dass dieselbe Aufgabe nur einmal steht.
4. **Prüfung:** Du bekommst die Liste als Zeilen `Nummer. Wer – Was – Bis wann` zum Korrigieren/Löschen; ein Skript parst deine Fassung zurück.
5. **Einteilen:** Aufgaben ohne Verantwortlichen landen in „offen“ und bekommen keine Mail.
6. **Entwürfe:** `letter_writer` schreibt pro Person einen kurzen Entwurf – **es wird nichts gesendet**.
7. **Überblick:** Aufgaben pro Person, die offenen, alle Entwürfe.

````markdown
---
name: besprechungsaufgaben
description: Zieht aus einem Besprechungs-Transkript die Aufgaben (wer, was, bis wann), zeigt die Liste zur Prüfung, entwirft pro Person eine Mail – ohne zu senden.
inputs:
  - name: file
    type: file
    label: Transkript
    description: Textdatei des Besprechungs-Transkripts (kann lang sein)
  - name: part_size
    type: number
    label: Wörter pro Abschnitt
    description: In Abschnitte dieser Größe wird das Transkript aufgeteilt
    default: 3000
    required: false
output: overview
steps:
  - id: read
    type: tool
    tool: read_file
    inputs:
      file_path: "{{ inputs.file }}"
  - id: chunk
    type: script
    script: chunk_transcript
    execution_mode: python
    inputs:
      text: "{{ steps.read }}"
      part_size: "{{ inputs.part_size }}"
  - id: extract
    type: loop
    over: "{{ steps.chunk.parts }}"
    item_var: part
    concurrency: 2
    on_error: collect
    steps:
      - id: tasks
        type: agent
        agent_id: data_extractor
        task_id: extract_tasks_section
        inputs:
          text: "{{ part }}"
  - id: collect
    type: script
    script: join_tasks
    execution_mode: python
    inputs:
      results: "{{ steps.extract }}"
  - id: maybe_merge
    type: condition
    condition: "steps.chunk.count > 1"
    then:
      - id: merge
        type: agent
        agent_id: task_merger
        task_id: merge_tasks
        inputs:
          tasks: "{{ steps.collect.tasks }}"
    else:
      - id: keep
        type: script
        script: keep_tasks
        execution_mode: python
        inputs:
          tasks: "{{ steps.collect.tasks }}"
  - id: review_format
    type: script
    script: format_tasks
    execution_mode: python
    inputs:
      tasks: "{{ steps.maybe_merge.tasks }}"
  - id: review
    type: hitl
    message: |
      Aus dem Transkript wurden **{{ steps.collect.count }}** Aufgaben gezogen.
      Jede Zeile: `Nummer. Wer – Was – Bis wann`; „(offen)“ = keine Angabe.
      Bitte Verantwortliche und Termine korrigieren oder Zeilen löschen.
      Aufgaben ohne Verantwortlichen bleiben in der Liste „offen“ und erhalten keine Mail.
    show: "{{ steps.review_format }}"
    form:
      - name: tasks_text
        type: textarea
        default: "{{ steps.review_format }}"
  - id: final
    type: script
    script: parse_tasks
    execution_mode: python
    inputs:
      text: "{{ steps.review.tasks_text }}"
  - id: group
    type: script
    script: group_tasks
    execution_mode: python
    inputs:
      tasks: "{{ steps.final.tasks }}"
  - id: drafts
    type: loop
    over: "{{ steps.group.persons }}"
    item_var: person
    concurrency: 2
    steps:
      - id: mail
        type: agent
        agent_id: letter_writer
        task_id: draft_task_mail
        inputs:
          name: "{{ person.name }}"
          tasks: "{{ person.tasks }}"
  - id: overview
    type: script
    script: build_overview
    execution_mode: python
    inputs:
      group: "{{ steps.group }}"
      drafts: "{{ steps.drafts }}"
---
# Besprechungsaufgaben

Der Flow liest das Transkript aus dem Arbeitsordner, teilt es in Abschnitte auf und zieht mit
`data_extractor` je Abschnitt alle Aufgaben (wer, was, bis wann). Bei mehr als einem Abschnitt
bündelt `task_merger` die Listen und führt dieselbe Aufgabe nur einmal auf.

Die Liste erscheint als Zeilen `Nummer. Wer – Was – Bis wann` zur Prüfung: du korrigierst
Verantwortliche und Termine oder löschst Einträge. Aufgaben ohne Verantwortlichen landen in
„offen“ und bekommen keine Mail. Danach schreibt `letter_writer` pro Person einen kurzen
Mail-Entwurf (wird **nicht** gesendet) und der Flow endet mit einem Überblick:
Aufgaben pro Person, die offenen und alle Entwürfe.

```python
def chunk_transcript(text, part_size=3000):
    try:
        part_size = int(part_size)
    except (TypeError, ValueError):
        part_size = 3000
    paragraphs = [p.strip() for p in (text or "").split("\n\n") if p.strip()]
    parts = []
    current = []
    words = 0
    for p in paragraphs:
        pw = len(p.split())
        if current and words + pw > part_size:
            parts.append("\n\n".join(current))
            current, words = [p], pw
        else:
            current.append(p)
            words += pw
    if current:
        parts.append("\n\n".join(current))
    return {"parts": parts, "count": len(parts)}
```

```python
def join_tasks(results):
    tasks = []
    for r in results or []:
        if isinstance(r, dict) and isinstance(r.get("tasks"), list):
            for t in r["tasks"]:
                if isinstance(t, dict):
                    tasks.append({
                        "who": str(t.get("who") or "").strip(),
                        "what": str(t.get("what") or "").strip(),
                        "due": str(t.get("due") or "").strip(),
                    })
    return {"tasks": tasks, "count": len(tasks)}
```

```python
def keep_tasks(tasks):
    tasks = [t for t in (tasks or []) if isinstance(t, dict)]
    return {"tasks": tasks, "count": len(tasks)}
```

```python
def format_tasks(tasks):
    lines = []
    for i, t in enumerate(tasks or [], 1):
        who = str(t.get("who") or "").strip() or "(offen)"
        what = str(t.get("what") or "").strip() or "(unbekannt)"
        due = str(t.get("due") or "").strip() or "(offen)"
        lines.append(f"{i}. {who} – {what} – {due}")
    return "\n".join(lines)
```

```python
def parse_tasks(text):
    def strip_number(line):
        head, sep, rest = line.partition(". ")
        if sep and head.strip().isdigit():
            return rest.strip()
        return line

    tasks = []
    for raw in (text or "").splitlines():
        line = strip_number(raw.strip())
        if not line:
            continue
        parts = [p.strip() for p in line.split(" – ")]
        if len(parts) >= 3:
            who, what, due = parts[0], " – ".join(parts[1:-1]), parts[-1]
        elif len(parts) == 2:
            who, what, due = parts[0], parts[1], ""
        else:
            who, what, due = "", parts[0], ""
        if who == "(offen)":
            who = ""
        if due == "(offen)":
            due = ""
        tasks.append({"who": who, "what": what, "due": due})
    return {"tasks": tasks, "count": len(tasks)}
```

```python
def group_tasks(tasks):
    tasks = [t for t in (tasks or []) if isinstance(t, dict)]
    per = {}
    order = []
    offen = []
    for t in tasks:
        who = str(t.get("who") or "").strip()
        if who:
            if who not in per:
                per[who] = []
                order.append(who)
            per[who].append(t)
        else:
            offen.append(t)
    persons = [{"name": n, "tasks": per[n]} for n in order]
    return {
        "persons": persons,
        "offen": offen,
        "person_count": len(persons),
        "open_count": len(offen),
        "count": len(tasks),
    }
```

```python
def build_overview(group, drafts):
    group = group or {}
    drafts = drafts or []
    lines = ["# Überblick", ""]
    lines.append(
        f"„{group.get('count', 0)}“ Aufgaben insgesamt "
        f"({group.get('person_count', 0)} Personen, {group.get('open_count', 0)} offen)."
    )
    lines.append("")
    lines.append("## Aufgaben pro Person")
    for p in group.get("persons", []):
        lines.append(f"- **{p['name']}** ({len(p['tasks'])})")
        for t in p["tasks"]:
            lines.append(f"  - {t.get('what', '')} – {t.get('due') or 'offen'}")
    offen = group.get("offen", [])
    if offen:
        lines.append("")
        lines.append("## Offen (keine verantwortliche Person, keine Mail)")
        for t in offen:
            lines.append(f"- {t.get('what', '')} – {t.get('due') or 'offen'}")
    lines.append("")
    lines.append("## Mail-Entwürfe (nicht gesendet)")
    if not drafts:
        lines.append("(keine Person mit Aufgaben)")
    for d in drafts:
        lines.append("")
        lines.append(f"### An: {d.get('recipient', '')}")
        lines.append(f"Betreff: {d.get('subject', '')}")
        lines.append("")
        lines.append(d.get("body", ""))
    return "\n".join(lines).strip()
```
````

Die drei neuen Aufgaben:

````markdown
---
name: extract_tasks_section
description: Zieht aus einem Abschnitt eines Besprechungs-Transkripts alle Aufgaben (wer, was, bis wann) als JSON, auch stille Zusagen.
input_variables:
  - text
output_format: json
output_schema:
  type: object
  properties:
    tasks:
      type: array
      description: Alle Aufgaben des Abschnitts; leere Liste, wenn keine
      items:
        type: object
        properties:
          who:
            type: string
            description: Name der verantwortlichen Person; leer, wenn keine genannt wird
          what:
            type: string
            description: Die Aufgabe in einem Satz
          due:
            type: string
            description: Fälligkeit oder Frist, wie im Transkript genannt; leer, wenn keine
        required: [who, what, due]
  required: [tasks]
---
Ziehe aus dem untenstehenden Abschnitt eines Besprechungs-Transkripts alle Aufgaben und Zusagen.

- Jede Aufgabe genau einmal: wer (Name der verantwortlichen Person), was (die Aufgabe in einem Satz), due (Fälligkeit oder Frist, wie genannt).
- Wenn das Transkript keine Person nennt, lass wer leer; wenn kein Termin genannt wird, lass due leer. Erfinde keine Namen und keine Termine.
- Nimm auch stille Zusagen mit („Ich kümmere mich drum“, „machen wir zusammen“) – aber nur, was im Text steht.
- Lasse Entscheidungen und Themen aus, die keine Aufgabe sind.

Antworte als JSON mit dem Feld tasks.

Transkript-Abschnitt:
{{ text }}
````

````markdown
---
name: merge_tasks
description: Dedupliziert und bündelt die Aufgaben aus den einzelnen Abschnitten eines Transkripts; dieselbe Aufgabe bleibt nur einmal erhalten.
input_variables:
  - tasks
output_format: json
output_schema:
  type: object
  properties:
    tasks:
      type: array
      description: Alle Aufgaben des Transkripts, entdupliziert
      items:
        type: object
        properties:
          who:
            type: string
            description: Name der verantwortlichen Person; leer, wenn keine genannt wird
          what:
            type: string
            description: Die Aufgabe in einem Satz
          due:
            type: string
            description: Fälligkeit oder Frist, wie genannt; leer, wenn keine
        required: [who, what, due]
  required: [tasks]
---
Die Liste enthält Aufgaben, die aus verschiedenen Teilen desselben Besprechungs-Transkripts gezogen wurden.

- Führe dieselbe Aufgabe, die mehrfach vorkommt, nur einmal auf.
- Übernimm dafür die jeweils am vollständigsten angegebenen Eintrag für wer und due.
- Ändere ansonsten nichts und erfinde nichts hinzu.

Antworte als JSON mit dem Feld tasks (who, what, due).

Aufgaben:
{{ tasks }}
````

````markdown
---
name: draft_task_mail
description: Kurzer Mail-Entwurf auf Deutsch an eine Person mit genau ihren Aufgaben aus der Besprechung (was, bis wann).
input_variables:
  - name
  - tasks
output_format: json
output_schema:
  type: object
  properties:
    recipient:
      type: string
      description: Name der Person, wie gegeben
    subject:
      type: string
      description: Kurzer Betreff
    body:
      type: string
      description: Der Mailtext, kurz, auf Deutsch
  required: [recipient, subject, body]
---
Schreibe einen kurzen Mail-Entwurf an {{ name }} mit den Aufgaben aus der Besprechung.

- recipient: genau der Name „{{ name }}“.
- subject: kurz, z. B. „Deine Aufgaben aus der Besprechung“.
- body: kurze Mail auf Deutsch: freundliche Anrede, die Aufgaben als Liste (eine pro Zeile, Frist in Klammern, bei keiner Frist „keine Frist genannt“), kurzer Schluss.
- Nimm genau die Aufgaben aus der Liste unten, in gleicher Reihenfolge, ohne sie zu verändern; füge nichts hinzu und streiche nichts.

Aufgaben:
{{ tasks }}
````

Der neue Agent für das Bündeln (einziger Schritt, der wirklich abwägen muss – deshalb ohne Tools, aber mit Thinking):

````markdown
---
name: task_merger
model: "default"
max_tool_turns: 0
---
Du bündelst die Aufgabenlisten der einzelnen Abschnitte eines Besprechungs-Transkripts.
Behalte dieselbe Aufgabe, die mehrfach vorkommt, nur einmal; übernimm dabei die jeweils am vollständigsten angegebenen Einträge für die verantwortliche Person und die Frist.
Ändere sonst nichts, erfinde keine Namen, Termine oder Aufgaben hinzu.
Antworte genau im vorgegebenen JSON-Format.
````

Wichtig: Der Flow hält bei der Prüfung an (Textfeld mit der Liste), ändert danach nichts Versendetes – es gibt bewusst keinen Absende-Schritt. Speichere im Flows-Editor den Flow zuerst, dann die drei Aufgaben und den Agent.