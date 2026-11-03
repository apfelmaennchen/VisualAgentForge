---
name: Text korrigieren
description: Korrigiert Rechtschreibung, Grammatik und Zeichensetzung eines Textes Absatz für Absatz und zeigt jede Änderung.
session_history: false
inputs:
  - name: text
    type: textarea
    label: Text
output: pruefung
steps:
  - id: absaetze
    type: tool
    tool: split_text
    inputs:
      text: "{{ inputs.text }}"
  # Je Absatz ein kleiner Aufruf, ohne Tools und ohne Thinking (Agent lektor)
  - id: korrigiert
    type: loop
    over: "{{ steps.absaetze.parts }}"
    item_var: absatz
    concurrency: 1
    on_error: collect
    steps:
      - id: absatz_korrigiert
        type: agent
        agent_id: lektor
        task_id: text_korrigieren
        inputs:
          text: "{{ absatz.text }}"
  - id: text
    type: tool
    tool: merge_texts
    inputs:
      parts: "{{ steps.korrigiert }}"
      fallbacks: "{{ steps.absaetze.parts | map(attribute='text') | list }}"
      by: "{{ steps.absaetze.by }}"
  - id: pruefung
    type: tool
    tool: compare_texts
    inputs:
      before: "{{ inputs.text }}"
      after: "{{ steps.text.text }}"
---

# Text korrigieren

Rechtschreibung, Grammatik und Zeichensetzung, sonst nichts: ein eigener
Schritt mit einem eigenen, schlanken Agenten (`lektor`: keine Tools, kein
Thinking), Absatz für Absatz. Jeder Aufruf sieht nur einen Absatz und nur
diesen einen Auftrag; so bleibt der Kontext klein und auch ein kleines
Modell (gemma4:12b) korrigiert zuverlässig. Läuft allein oder als Teil
anderer Flows (z. B. *Arbeitszeugnis – redigieren*).

| Schritt | Was passiert |
|---|---|
| `absaetze` | `split_text`: Absätze, bei Text aus einer PDF ohne Leerzeilen die Zeilen |
| `korrigiert` | Je Absatz `text_korrigieren` mit dem Agenten `lektor` |
| `text` | `merge_texts`: zusammen, ohne Vorrede des Modells; fehlt eine Antwort, bleibt das Original |
| `pruefung` | `compare_texts`: jeder geänderte Satz vorher/nachher, damit du jede Korrektur siehst |
