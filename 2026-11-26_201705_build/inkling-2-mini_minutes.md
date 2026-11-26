Der Fehler war das Ausgabeformat: Die Fluss-Datei muss allein in einem ````markdown-Block stehen (ohne verschachtelte Führungen und Prosa darum herum). Außerdem habe ich den Mail-Loop vereinfacht (der innere Format-Schritt gibt es nicht mehr; die Aufgabenliste geht direkt als Daten an die Aufgabe) und die Python-Join-Zeilen mit `"\n"` korrigiert.

`````markdown
---
name: Aufgaben aus Besprechung
description: Zieht Aufgaben (wer, was, bis wann) aus einem Transkript heraus, prüft sie mit dem Nutzer, entwirft pro Person einen Mail-Entwurf und gibt einen Überblick aus. Nichts wird gesendet.
inputs:
  - name: file
    type: file
    label: "Transkript"
    description: "Textdatei im Arbeitsordner"
output: overview
steps:
  - id: read
    type: tool
    tool: read_file
    inputs:
      file_path: "{{ inputs.file }}"
  - id: chunks
    type: script
    script: chunk_transcript
    execution_mode: python
    inputs:
      text: "{{ steps.read }}"
  - id: extract_all
    type: loop
    over: "{{ steps.chunks.parts }}"
    item_var: part
    concurrency: 2
    on_error: collect
    steps:
      - id: extrakt
        type: agent
        agent_id: data_extractor
        task_id: extract_aufgaben
        inputs:
          text: "{{ part.text }}"
  - id: deduped
    type: script
    script: dedupe
    execution_mode: python
    inputs:
      results: "{{ steps.extract_all }}"
  - id: review_text
    type: script
    script: format_review
    execution_mode: python
    inputs:
      tasks: "{{ steps.deduped }}"
  - id: review
    type: hitl
    message: "Prüfe die Aufgaben-Liste. Im Feld unten kannst du Verantwortliche und Termine korrigieren oder Einträge löschen (Zeile entfernen oder 'gestrichen' markieren). Nichts wird gesendet."
    show: "{{ steps.review_text }}"
    form:
      - name: liste
        type: textarea
        label: "Aufgaben-Liste (korrigiert hier direkt)"
        default: "{{ steps.review_text }}"
  - id: parsed
    type: agent
    agent_id: data_extractor
    task_id: parse_aufgaben
    inputs:
      aufgaben: "{{ steps.review.liste }}"
  - id: grouped
    type: script
    script: group_tasks
    execution_mode: python
    inputs:
      tasks: "{{ steps.parsed.tasks }}"
  - id: drafts
    type: loop
    over: "{{ steps.grouped.personen }}"
    item_var: person
    concurrency: 2
    steps:
      - id: mail
        type: agent
        agent_id: letter_writer
        task_id: draft_person_mail
        inputs:
          person: "{{ person }}"
          aufgaben: "{{ steps.grouped.by_person[person] }}"
  - id: overview
    type: script
    script: overview
    execution_mode: python
    inputs:
      grouped: "{{ steps.grouped }}"
      drafts: "{{ steps.drafts }}"
---
# Aufgaben aus Besprechung

Liest das Transkript (`inputs.file`) ein, splittet es in Abschnitte (~1500 Wörter), extrahiert Aufgaben (wer, was, bis wann) pro Abschnitt, dedupliziert sie, zeigt die Liste zur Prüfung (Review-Step), fasst die korrigierte Liste pro Person zusammen, entwirft pro Person einen kurzen Mail-Entwurf und gibt am Ende einen Überblick aus. Es wird nichts gesendet.

```python
def chunk_transcript(text, words_per=1500):
    words = text.split()
    parts = []
    for i in range(0, len(words), words_per):
        w = words[i:i + words_per]
        parts.append({"n": len(parts) + 1, "text": " ".join(w), "words": len(w)})
    return {"parts": parts}

def dedupe(results):
    seen = set()
    out = []
    for res in results:
        if not isinstance(res, dict):
            continue
        for t in res.get("tasks", []) or []:
            if not isinstance(t, dict):
                continue
            task = (t.get("task") or "").strip()
            if not task:
                continue
            person = (t.get("person") or "").strip()
            deadline = (t.get("deadline") or "").strip()
            key = (person.lower(), " ".join(task.lower().split()))
            if key in seen:
                continue
            seen.add(key)
            out.append({"person": person, "task": task, "deadline": deadline})
    return out

def format_review(tasks):
    if not tasks:
        return "Keine Aufgaben gefunden."
    lines = []
    for i, t in enumerate(tasks, 1):
        p = t["person"] if t["person"] else "offen"
        d = f" – bis {t['deadline']}" if t["deadline"] else ""
        lines.append(f"{i}. [{p}] {t['task']}{d}")
    return "\n".join(lines)

def group_tasks(tasks):
    by = {}
    offene = []
    for t in tasks:
        if not isinstance(t, dict):
            continue
        person = (t.get("person") or "").strip()
        task = (t.get("task") or "").strip()
        deadline = (t.get("deadline") or "").strip()
        if not task:
            continue
        if person:
            by.setdefault(person, []).append({"task": task, "deadline": deadline})
        else:
            offene.append({"task": task, "deadline": deadline})
    return {"by_person": by, "offene": offene, "personen": list(by.keys())}

def overview(grouped, drafts):
    persons = grouped.get("personen", []) if isinstance(grouped, dict) else []
    offene = grouped.get("offene", []) if isinstance(grouped, dict) else []
    by_person = grouped.get("by_person", {}) if isinstance(grouped, dict) else {}
    lines = ["# Überblick: Aufgaben aus der Besprechung", "", "## Aufgaben pro Person"]
    for p in persons:
        n = len(by_person.get(p, []))
        lines.append(f"- {p}: {n} Aufgabe(n)")
    lines.append("")
    lines.append("## Offen (ohne Verantwortliche, keine Mail)")
    if offene:
        for t in offene:
            d = f" (bis {t['deadline']})" if t["deadline"] else ""
            lines.append(f"- {t['task']}{d}")
    else:
        lines.append("- keine")
    lines.append("")
    lines.append("## Mail-Entwürfe pro Person (nicht versendet)")
    for p, d in zip(persons, drafts if isinstance(drafts, list) else []):
        lines.append(f"### {p}")
        lines.append(str(d) if d else "(Entwurf fehlgeschlagen)")
    lines.append("")
    mit = sum(len(v) for v in by_person.values())
    lines.append(f"Gesamt: {mit} Aufgaben mit Verantwortlichen, {len(offene)} offen, {len(persons)} Mail-Entwürfe.")
    return "\n".join(lines)
```
`````

`````markdown
---
name: extract_aufgaben
description: Zieht aus einem Textabschnitt einer Besprechung alle Aufgaben heraus (wer, was, bis wann).
input_variables: [text]
output_format: json
output_schema:
  type: object
  properties:
    tasks:
      type: array
      items:
        type: object
        properties:
          person:
            type: string
            description: Person bzw. Rolle, die die Aufgabe hat; leer (""), wenn keine genannt
          task:
            type: string
            description: Was zu tun ist, kurz
          deadline:
            type: string
            description: Termin oder Frist; leer (""), wenn keine genannt
        required: [person, task]
  required: [tasks]
---
Du erhältst einen Abschnitt eines Meeting-Transkripts. Ziehe jede Aufgabe heraus, die dort besprochen wird.

Für jede Aufgabe:
- person: Name oder Rolle aus dem Text; leer (""), wenn keine Person genannt ist.
- task: was zu tun ist, kurz in einem Satz.
- deadline: Termin oder Frist aus dem Text; leer (""), wenn keine genannt.

Gib nur tatsächlich besprochene Aufgaben zurück, keine Annahmen.

Text:
{{ text }}
`````

`````markdown
---
name: parse_aufgaben
description: Parst eine von der Reviewerin korrigierte Aufgaben-Liste (Textzeilen) in JSON mit person/task/deadline.
input_variables: [aufgaben]
output_format: json
output_schema:
  type: object
  properties:
    tasks:
      type: array
      items:
        type: object
        properties:
          person:
            type: string
            description: Person; leer (""), wenn offen
          task:
            type: string
            description: Was zu tun ist
          deadline:
            type: string
            description: Termin oder Frist; leer (""), wenn keine genannt
        required: [person, task]
  required: [tasks]
---
Du erhältst die von der Reviewerin korrigierte Aufgaben-Liste aus einer Besprechung als Text. Sie enthält Zeilen der Form "N. [Person] Aufgabe (bis Frist)" oder ähnliche Textzeilen. Übersetze jede Zeile in eine Aufgabe.

Regeln:
- Zeilen, die gelöscht wurden (z. B. mit "gestrichen" oder "entfernt" markiert), oder leere Zeilen ignorieren.
- person: der Name/die Rolle; leer (""), wenn offen ("[offen]" oder keine Person).
- task: was zu tun ist, als eigener kurzer Satz.
- deadline: der Frist-Text, z. B. "bis Freitag"; leer (""), wenn keine Frist steht.

Aufgaben:
{{ aufgaben }}
`````

`````markdown
---
name: draft_person_mail
description: Schreibt einen kurzen, persönlichen E-Mail-Entwurf an eine Person mit genau ihren Aufgaben.
input_variables: [person, aufgaben]
output_format: text
---
Schreibe einen kurzen E-Mail-Entwurf an die Person „{{ person }}". Die Aufgabe: genau die hier aufgelisteten Aufgaben übergeben — nicht mehr, nicht weniger.

Aufgaben:
{{ aufgaben }}

Format: Betreff-Zeile "Betreff: Aufgaben aus der Besprechung", Anrede, kurze Begrüßung, die Aufgaben als nummerierte Liste (inkl. Fristen wie angegeben), ein Satz Verabschiedung. Deutsch, locker, freundlich. Keine Erfindungen (keine Firmen, keine Fristen, die nicht da stehen). Nichts senden.
`````

Prüfen musst du den Datei-Upload (`file` = Transkript-Textdatei), das Editierfeld im Review-Schritt (Zeilen korrigieren/löschen) und die drei neuen Tasks per Klick ins Inspect-Tool einfügen. Der Flow sendet nichts; die Mails bleiben Entwürfe im Überblick-Ergebnis.