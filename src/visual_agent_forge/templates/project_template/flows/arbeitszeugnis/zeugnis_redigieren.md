---
name: Arbeitszeugnis – redigieren
description: Überarbeitet ein Arbeitszeugnis Abschnitt für Abschnitt (Endzeugnis, Länge, freie Hinweise), ohne die Bewertung zu ändern, korrigiert danach auf Wunsch die Rechtschreibung in einem eigenen Schritt und zeigt, was sich geändert hat.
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

  # 2. Je Abschnitt ein kleiner Aufruf mit nur seinen Aufträgen (ohne
  #    Rechtschreibung: die kommt danach als eigener Schritt)
  - id: redigiert
    type: loop
    over: "{{ steps.abschnitte }}"
    item_var: abschnitt
    concurrency: 1
    steps:
      - id: noetig
        type: condition
        # Die Unternehmensdarstellung bleibt im Präsens: das Endzeugnis allein ist dort kein Auftrag
        condition: "inputs.endzeugnis and abschnitt.abschnitt not in ['Ort und Datum', 'Unternehmen'] or inputs.hinweise and abschnitt.abschnitt != 'Ort und Datum' or abschnitt.ziel_woerter"
        then:
          - id: neu
            type: agent
            agent_id: zeugnis_schreiber
            task_id: zeugnis_abschnitt
            inputs:
              abschnitt: "{{ abschnitt.abschnitt }}"
              text: "{{ abschnitt.text }}"
              endzeugnis: "{{ inputs.endzeugnis }}"
              zielnote: "{{ inputs.zielnote }}"
              austritt: "{{ inputs.austritt or '' }}"
              ziel_woerter: "{{ abschnitt.ziel_woerter or '' }}"
              hinweise: "{{ inputs.hinweise or '' }}"
              geschuetzt: "{{ inputs.geschuetzt or [] }}"

  # 3. Zusammensetzen (nicht überarbeitete Abschnitte im Original)
  - id: text
    type: tool
    tool: merge_texts
    inputs:
      parts: "{{ steps.redigiert }}"
      fallbacks: "{{ steps.abschnitte | map(attribute='text') | list }}"

  # 4. Auf Wunsch: Rechtschreibung, Grammatik, Zeichensetzung als eigener
  #    Flow mit eigenem Agenten (proofreader: keine Tools, kein Thinking)
  - id: korrektur
    type: condition
    condition: "inputs.korrektur"
    then:
      - id: korrigiert
        type: flow
        flow_ref: proofread_text
        inputs:
          text: "{{ steps.text.text }}"

  # 5. Was sich gegenüber dem Original geändert hat
  - id: pruefung
    type: tool
    tool: compare_texts
    inputs:
      before: "{{ inputs.zeugnis }}"
      after: "{{ steps.korrektur.text if steps.korrektur else steps.text.text }}"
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
| `redigiert` | Je Abschnitt `zeugnis_abschnitt` mit dem Agenten `zeugnis_schreiber`: nur dessen Aufträge (Endzeugnis: Zeitform außer bei Unternehmensdarstellung und Persönlichkeitsmerkmalen, die im Präsens bleiben, Überschrift, Enddatum, neue Schlussformel in der Zielnote; Kürzen; Hinweise); bewertende Formulierungen bleiben wörtlich; ein Abschnitt ohne Auftrag wird nicht geschickt |
| `text` | `merge_texts` setzt zusammen; ein Abschnitt ohne Auftrag bleibt im Original |
| `korrektur` | Nur mit *Rechtschreibung und Form korrigieren*: der Flow **Proofread a text**, Absatz für Absatz mit dem Agenten `proofreader` (nur Rechtschreibung, Grammatik, Zeichensetzung; keine Tools, kein Thinking), am fertigen Text, so dass er auch Fehler der Redaktion findet |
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
