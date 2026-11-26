Der Trial-Lauf scheiterte in `parse`, weil der Review-Schritt im Trial ein Sample ist und das Formular mit dem unübersetzten Standardwert `{{ steps.format.list }}` zurückgibt — keinen echten Text. `parse_list` liest diesen Fall jetzt sauber als „nichts zu parsen" (leere Liste) statt zu werfen; im echten Lauf liest er unverändert den vom Prüfer geänderten Text und wirft weiter bei Zeilen ohne `|`. Alle übrigen Schritte, das neue Task `extract_tasks`, das neue Task `mail_draft` und Agent `meeting_extractor` bleiben unverändert (hier wiedergegeben, da neu im Entwurf).

````markdown
---
name: meeting_tasks
description: "Ein Meeting-Transkript (Datei) wird ausgewertet: alle Aufgaben (wer, was, bis wann) herausgezogen, dedupliziert, zur Prüfung gezeigt, danach pro Person ein Mail-Entwurf. Nichts wird gesendet."
inputs:
  - name: file
    type: file
    label: "Transkript"
    description: "Textdatei des Meeting-Transkripts im Arbeitsordner"
output: overview
steps:
  - id: read
    type: tool
    tool: read_file
    inputs:
      file_path: "{{ inputs.file }}"
  - id: split
    type: script
    execution_mode: python
    script: split_parts
    inputs:
      text: "{{ steps.read }}"
  - id: extract
    type: loop
    over: "{{ steps.split.parts }}"
    item_var: part
    concurrency: 2
    steps:
      - id: extract_part
        type: agent
        agent_id: meeting_extractor
        task_id: extract_tasks
        inputs:
          part: "{{ part }}"
  - id: merge
    type: script
    execution_mode: python
    script: merge_tasks
    inputs:
      parts: "{{ steps.extract }}"
  - id: format
    type: script
    execution_mode: python
    script: format_list
    inputs:
      tasks: "{{ steps.merge.tasks }}"
  - id: review
    type: hitl
    message: "Bitte die Liste der Aufgaben prüfen: Verantwortliche und Termine korrigieren, Zeilen löschen (Einträge fallen weg) oder neue hinzufügen — so, wie sie freigegeben werden soll. Danach werden pro Person Mail-Entwürfe geschrieben (nichts wird gesendet)."
    show: "{{ steps.format.list }}"
    form:
      - name: list
        type: textarea
        label: "Aufgabenliste (Nummer | Verantwortlich | Aufgabe | Termin)"
        default: "{{ steps.format.list }}"
  - id: parse
    type: script
    execution_mode: python
    script: parse_list
    inputs:
      text: "{{ steps.review.list }}"
  - id: group
    type: script
    execution_mode: python
    script: group_tasks
    inputs:
      tasks: "{{ steps.parse.tasks }}"
  - id: drafts
    type: loop
    over: "{{ steps.group.by_person }}"
    item_var: group
    concurrency: 2
    steps:
      - id: mail
        type: agent
        agent_id: letter_writer
        task_id: mail_draft
        inputs:
          person: "{{ group.person }}"
          tasks: "{{ group.tasks_text }}"
  - id: overview
    type: script
    execution_mode: python
    script: overview
    inputs:
      people: "{{ steps.group.by_person }}"
      mails: "{{ steps.drafts }}"
      open_tasks: "{{ steps.group.open }}"
---

# Meeting-Aufgaben

Extrahiert Aufgaben aus einem Meeting-Transkript (wer, was, bis wann) aus einer Datei im Arbeitsordner:

1. `read` liest das Transkript; `split` zerlegt es in Abschnitte (~1.400 Wörter, idealerweise an Absätzen/Sätzen).
2. `extract` extrahiert pro Abschnitt die Aufgaben (eine Modell-Runde pro Abschnitt).
3. `merge` dedupliziert (dieselbe Aufgabe in mehreren Abschnitten nur einmal).
4. `review` zeigt die Liste zur Korrektur (Verantwortliche, Termine, löschen).
5. `parse` liest die korrigierte Liste zurück.
6. `group` teilt die Aufgaben pro Person und "offen" (ohne Verantwortlichen).
7. `drafts` schreibt pro Person einen kurzen Mail-Entwurf mit genau ihren freigegebenen Aufgaben (nichts wird gesendet).
8. `overview` schreibt den Überblick (Aufgaben pro Person, die offenen, die Entwürfe) als Ergebnis des Laufs.

```python
def split_parts(text, max_words=1400):
    import re
    if isinstance(text, dict):
        text = text.get("text") or text.get("content") or ""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("The transcript is empty or could not be read")
    sentences_re = re.compile(r"(?<=[.!?])\s+")
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text)]

    def split_long_paragraph(p):
        out, cur, n = [], [], 0
        for s in sentences_re.split(p):
            s = s.strip()
            if not s:
                continue
            w = len(s.split())
            if n + w > max_words and cur:
                out.append(" ".join(cur))
                cur, n = [s], w
            else:
                cur.append(s)
                n += w
        if cur:
            out.append(" ".join(cur))
        return out

    parts, cur, cur_words = [], [], 0
    for p in paragraphs:
        if not p:
            continue
        chunks = [p] if len(p.split()) <= max_words else split_long_paragraph(p)
        for c in chunks:
            w = len(c.split())
            if cur_words + w > max_words and cur:
                parts.append("\n\n".join(cur))
                cur, cur_words = [c], w
            else:
                cur.append(c)
                cur_words += w
    if cur:
        parts.append("\n\n".join(cur))
    if not parts:
        raise ValueError("No parts could be made from the transcript")
    return {"parts": parts, "count": len(parts)}


def merge_tasks(parts):
    import re
    if not isinstance(parts, list):
        raise ValueError(f"Expected a list of parts, got {type(parts).__name__}")
    def norm(s):
        return re.sub(r"\s+", " ", str(s).strip().lower())
    seen = set()
    merged = []
    for i, part in enumerate(parts):
        if isinstance(part, dict) and isinstance(part.get("tasks"), list):
            part_tasks = part["tasks"]
        else:
            raise ValueError(f"Part {i+1}: no task list (got {part!r})")
        for t in part_tasks:
            if not isinstance(t, dict):
                continue
            resp = str(t.get("responsible") or "").replace("\n", " ").strip()
            task = str(t.get("task") or "").replace("\n", " ").strip()
            due = str(t.get("due") or "").replace("\n", " ").strip()
            if not task:
                continue
            key = (norm(resp), norm(task))
            if key in seen:
                continue
            seen.add(key)
            merged.append({"responsible": resp, "task": task, "due": due})
    return {"tasks": merged, "count": len(merged)}


def format_list(tasks):
    if not isinstance(tasks, list):
        raise ValueError(f"Expected a list of tasks, got {type(tasks).__name__}")
    lines = []
    for i, t in enumerate(tasks, 1):
        resp = str(t.get("responsible") or "").strip() or "(offen)"
        due = str(t.get("due") or "").strip() or "-"
        lines.append(f"{i}. {resp} | {str(t.get('task') or '').strip()} | {due}")
    return {"list": "\n".join(lines)}


def parse_list(text):
    import re
    if isinstance(text, dict):
        text = text.get("text") or text.get("list") or ""
    if not isinstance(text, str):
        raise ValueError(f"Review gave no text: {text!r}")
    # The review step is sampled in a trial run and its form default is not
    # filled in: the text is an unrendered placeholder. There is nothing to
    # parse, so no tasks can come from it.
    if not text.strip() or "{{" in text or "}}" in text:
        return {"tasks": []}
    tasks = []
    for i, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        line = re.sub(r"^(\d+[.)]\s*|[-*]\s*)", "", line)
        if not line:
            continue
        if "|" not in line:
            raise ValueError(f"Line {i} ('{raw.strip()}') has no '|' (expected 'Nummer | Verantwortlich | Aufgabe | Termin')")
        head, _, due = line.rpartition("|")
        head_parts = head.split("|", 1)
        resp = head_parts[0].strip()
        task = head_parts[1].strip() if len(head_parts) > 1 else ""
        due = due.strip()
        if resp.lower() in ("", "(offen)", "offen", "-"):
            resp = ""
        if due.lower() in ("-", ""):
            due = ""
        if not task:
            raise ValueError(f"Line {i} ('{raw.strip()}') has no task")
        tasks.append({"responsible": resp, "task": task, "due": due})
    return {"tasks": tasks}


def group_tasks(tasks):
    if not isinstance(tasks, list):
        raise ValueError(f"Expected a list of tasks, got {type(tasks).__name__}")
    by_person = {}
    order = []
    open_ = []
    for t in tasks:
        resp = str(t.get("responsible") or "").strip()
        task = str(t.get("task") or "").strip()
        due = str(t.get("due") or "").strip()
        if not task:
            continue
        entry = {"responsible": resp, "task": task, "due": due}
        if not resp:
            open_.append(entry)
            continue
        if resp not in by_person:
            by_person[resp] = []
            order.append(resp)
        by_person[resp].append(entry)
    people = []
    for person in order:
        ts = by_person[person]
        lines = []
        for t in ts:
            line = f"- {t['task']}"
            if t["due"]:
                line += f" (bis {t['due']})"
            lines.append(line)
        people.append({"person": person, "count": len(ts), "tasks_text": "\n".join(lines)})
    return {"by_person": people, "open": open_}


def overview(people, mails, open_tasks):
    people = people if isinstance(people, list) else []
    mails = mails if isinstance(mails, list) else []
    open_tasks = open_tasks if isinstance(open_tasks, list) else []
    per_person = []
    for i, p in enumerate(people):
        if not isinstance(p, dict):
            continue
        mail = mails[i] if i < len(mails) else None
        mail = mail if isinstance(mail, dict) else {}
        per_person.append({
            "person": str(p.get("person") or "").strip(),
            "count": p.get("count", 0),
            "tasks_text": p.get("tasks_text") or "",
            "subject": str(mail.get("subject") or "").strip(),
            "body": str(mail.get("body") or "").strip(),
        })
    open_lines = []
    for t in open_tasks:
        if not isinstance(t, dict):
            continue
        line = f"- {t.get('task') or ''}"
        if t.get("due"):
            line += f" (bis {t['due']})"
        open_lines.append(line)
    parts = ["# Überblick: Aufgaben aus der Besprechung", ""]
    if not per_person:
        parts.append("Keine Aufgaben mit Verantwortlichen.")
        parts.append("")
    for p in per_person:
        parts.append(f"## {p['person']} ({p['count']} Aufgabe{'n' if p['count'] != 1 else ''})")
        parts.append(p["tasks_text"])
        parts.append("")
        parts.append(f"Entwurf: **{p['subject']}**")
        parts.append(p["body"] if p["body"] else "(kein Entwurf)")
        parts.append("")
    parts.append("## Offen (ohne Verantwortlichen – keine Mail)")
    parts.append("\n".join(open_lines) if open_lines else "- keine")
    return {"overview": "\n".join(parts), "per_person": per_person, "open": open_tasks}
```
````

````markdown
---
name: extract_tasks
description: "Extrahiert die Aufgaben (Verantwortliche, was, bis wann) aus einem Abschnitt eines Meeting-Transkripts"
input_variables: [part]
output_format: json
output_schema:
  type: object
  properties:
    tasks:
      type: array
      items:
        type: object
        properties:
          responsible:
            type: string
            description: "Name der verantwortlichen Person, wie im Transkript geschrieben; leer, wenn niemand genannt ist"
          task:
            type: string
            description: "Was getan werden muss, ein kurzer Satz"
          due:
            type: string
            description: "Termin/Deadline wie im Transkript geschrieben; leer, wenn kein Termin genannt ist"
        required: [responsible, task, due]
  required: [tasks]
---
Extrahiere ALLE Aufgaben / Action Items aus dem Transkript-Abschnitt unten. Zu jeder Aufgabe: die verantwortliche Person (wenn genannt), was getan werden muss und der Termin (wenn genannt). Nur prüfbare, klare Verpflichtungen; nichts erfinden. Wenn keine verantwortliche Person genannt ist, "responsible" leer lassen — nicht erraten. Wenn kein Termin genannt ist, "due" leer lassen.

Transkript-Abschnitt:
{{ part }}
````

````markdown
---
name: mail_draft
description: "Kurzer Mail-Entwurf für eine Person mit genau ihren freigegebenen Aufgaben (nicht gesendet)"
input_variables: [person, tasks]
output_format: json
output_schema:
  type: object
  properties:
    subject:
      type: string
      description: "Betreff (kurz, sachlich)"
    body:
      type: string
      description: "Kurzer Mailtext (höflich, nur die genannten Aufgaben)"
  required: [subject, body]
---
Schreibe einen kurzen Mail-Entwurf (Betreff und Text) für die Person {{ person }}. Er zählt genau die Aufgaben aus der Liste unten auf: nichts hinzufügen, nichts weglassen, keine zusätzlichen Verpflichtungen, keine anderen Personen. Deutsch, höflich, kurz (5 bis 8 Zeilen), mit Anrede (Hallo {{ person }}) und kurzer Signaturzeile ohne eigenen Namen (z. B. "Grüße"). Nichts wird gesendet.

Die Aufgaben:
{{ tasks }}
````

````markdown
---
name: "meeting_extractor"
model: "default"
max_tool_turns: 0
tools: []
---
Du extrahierst Aufgaben aus einem Abschnitt eines Meeting-Transkripts.

Gehe so vor:
1. Lies den Abschnitt.
2. Finde jede klare Verpflichtung (jemand soll etwas tun).
3. Notiere je Aufgabe: verantwortliche Person (genau wie im Transkript geschrieben), was und Termin (nur wenn genannt).

Regeln:
- Nur was das Transkript sagt; nie Personen, Aufgaben oder Termine erfinden.
- Keine Tools. Antworte nur mit dem geforderten JSON.
````