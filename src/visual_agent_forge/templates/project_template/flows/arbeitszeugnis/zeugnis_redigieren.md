---
name: Arbeitszeugnis – redigieren
description: Überarbeitet ein Arbeitszeugnis Abschnitt für Abschnitt (Endzeugnis, Rechtschreibung, Länge, freie Hinweise), ohne die Bewertung zu ändern, und zeigt, was sich geändert hat.
session_history: false
inputs:
  - name: zeugnis
    type: textarea
    label: Zeugnistext
  - name: endzeugnis
    type: bool
    label: Auf Endzeugnis umstellen
    default: false
  - name: zielnote
    type: choice
    label: Note der Schlussformel (Endzeugnis)
    options: ["1", "2", "3", "4", "5"]
    default: "2"
  - name: austritt
    type: textarea
    label: Austritt (für das Endzeugnis)
    required: false
    description: "Datum und Grund, z. B. 'zum 30. September 2026 auf eigenen Wunsch'"
  - name: korrektur
    type: bool
    label: Rechtschreibung und Form korrigieren
    default: false
  - name: max_woerter
    type: number
    label: Höchstens so viele Wörter
    required: false
  - name: hinweise
    type: textarea
    label: Hinweise (frei)
    required: false
    description: "z. B. 'Unternehmensdarstellung auf zwei Sätze straffen'"
  - name: geschuetzt
    type: list
    label: Bewertende Formulierungen, die wörtlich bleiben
    required: false
output: pruefung
steps:
  # 1. Teile (Absätze, bei PDF-Text Zeilen) und wozu sie gehören
  - id: teile
    type: tool
    tool: split_text
    inputs:
      text: "{{ inputs.zeugnis }}"
  - id: gliederung
    type: agent
    agent_id: zeugnis_pruefer
    task_id: zeugnis_gliedern
    inputs:
      teile: "{{ steps.teile.parts }}"
  - id: abschnitte
    type: script
    script: abschnitte
    execution_mode: python
    inputs:
      teile: "{{ steps.teile.parts }}"
      gliederung: "{{ steps.gliederung }}"
      max_woerter: "{{ inputs.max_woerter }}"

  # 2. Je Abschnitt ein kleiner Aufruf mit nur seinen Aufträgen; Ort und
  #    Datum bleiben, wenn nichts zu korrigieren ist
  - id: redigiert
    type: loop
    over: "{{ steps.abschnitte }}"
    item_var: abschnitt
    concurrency: 1
    steps:
      - id: noetig
        type: condition
        condition: "(inputs.endzeugnis and abschnitt.abschnitt != 'Ort und Datum') or inputs.korrektur or abschnitt.ziel_woerter or (inputs.hinweise and abschnitt.abschnitt != 'Ort und Datum')"
        then:
          - id: neu
            type: agent
            agent_id: zeugnis_pruefer
            task_id: zeugnis_abschnitt
            inputs:
              abschnitt: "{{ abschnitt.abschnitt }}"
              text: "{{ abschnitt.text }}"
              endzeugnis: "{{ inputs.endzeugnis }}"
              zielnote: "{{ inputs.zielnote }}"
              austritt: "{{ inputs.austritt or '' }}"
              korrektur: "{{ inputs.korrektur }}"
              ziel_woerter: "{{ abschnitt.ziel_woerter or '' }}"
              hinweise: "{{ inputs.hinweise or '' }}"
              geschuetzt: "{{ inputs.geschuetzt or [] }}"

  # 3. Zusammensetzen (nicht überarbeitete Abschnitte im Original) und prüfen
  - id: text
    type: tool
    tool: merge_texts
    inputs:
      parts: "{{ steps.redigiert }}"
      fallbacks: "{{ steps.abschnitte | map(attribute='text') | list }}"
  - id: pruefung
    type: tool
    tool: compare_texts
    inputs:
      before: "{{ inputs.zeugnis }}"
      after: "{{ steps.text.text }}"
      keep: "{{ inputs.geschuetzt or [] }}"
      max_words: "{{ inputs.max_woerter }}"
---

# Arbeitszeugnis – redigieren

Überarbeitet ein Zeugnis so, wie Zeugnisgeneratoren arbeiten: Abschnitt für
Abschnitt. Jeder Aufruf sieht nur einen Abschnitt und nur die Aufträge, die
ihn betreffen; ein lokales Modell muss nicht das ganze Zeugnis auf einmal
im Blick behalten. Läuft allein oder als Teil von *Arbeitszeugnis prüfen*.

| Schritt | Was passiert |
|---|---|
| `teile` | `split_text`: Absätze, bei Text aus einer PDF ohne Leerzeilen die Zeilen |
| `gliederung` | Das Modell ordnet jeden Teil einem Abschnitt zu (Einleitung, Aufgaben, Leistung …), ohne Text zu schreiben |
| `abschnitte` | Python: aufeinanderfolgende Teile eines Abschnitts zusammen; bei einer Wortgrenze bekommen erst Unternehmen, dann Aufgaben eine Zielzahl, die Bewertung nie |
| `redigiert` | Je Abschnitt `zeugnis_abschnitt`: nur dessen Aufträge (Endzeugnis: Zeitform, Überschrift, Enddatum, neue Schlussformel in der Zielnote; Rechtschreibung; Kürzen; Hinweise); bewertende Formulierungen bleiben wörtlich |
| `text` | `merge_texts` setzt zusammen; ein Abschnitt ohne Auftrag bleibt im Original |
| `pruefung` | `compare_texts`: was sich geändert hat, Wortzahl, welche geschützte Formulierung nicht mehr wörtlich dasteht |

```python
def abschnitte(teile, gliederung, max_woerter=None):
    art = {g.get("nr"): g.get("abschnitt") for g in (gliederung or {}).get("abschnitte") or []}
    liste = []
    for teil in teile:
        name = art.get(teil["nr"], "Sonstiges")
        if liste and liste[-1]["abschnitt"] == name:
            liste[-1]["text"] += "\n" + teil["text"]
        else:
            liste.append({"abschnitt": name, "text": teil["text"]})
    # Zu lang: zuerst die Unternehmensdarstellung kürzen, dann die Aufgaben
    zuviel = sum(len(a["text"].split()) for a in liste) - int(max_woerter or 10**6)
    for a in liste:
        woerter = len(a["text"].split())
        kuerzen = min(zuviel, woerter - 20) if zuviel > 0 and a["abschnitt"] in ("Unternehmen", "Aufgaben") else 0
        a["ziel_woerter"] = woerter - kuerzen if kuerzen > 0 else None
        zuviel -= max(kuerzen, 0)
    return liste
```
