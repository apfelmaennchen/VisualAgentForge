---
name: Arbeitszeugnis – anpassen
description: Bringt die bewerteten Sätze eines Arbeitszeugnisses auf eine Zielnote, Satz für Satz (anheben oder wahrheitsgemäß absenken), und baut die neuen Sätze wörtlich in den Text ein.
session_history: false
inputs:
  - name: zeugnis
    type: textarea
    label: Zeugnistext
  - name: befunde
    type: textarea
    label: Befunde der Prüfung
    description: Das Ergebnis von *Arbeitszeugnis – prüfen (Sätze)*, der Schritt `bewertung` von *Arbeitszeugnis prüfen* (jeder Satz mit Bereich, Zitat und Note)
  - name: zielnote
    type: choice
    label: Zielnote
    options: ["1", "2", "3", "4", "5"]
    default: "2"
  - name: hinweise
    type: textarea
    label: Hinweise (frei)
    required: false
output: "{{ dict(steps.entwurf, edits=steps.aenderungen.edits, insertions=steps.aenderungen.insertions, offen=steps.aenderungen.offen) }}"
steps:
  # 1. Code sucht zu jedem Zitat mit anderer Note den ganzen Satz im Text:
  #    das Modell muss nichts abschreiben
  - id: saetze
    type: tool
    tool: split_text
    inputs:
      text: "{{ inputs.zeugnis }}"
      by: sentence
  - id: liste
    type: script
    script: zu_aendern
    execution_mode: python
    inputs:
      saetze: "{{ steps.saetze.parts }}"
      befunde: "{{ inputs.befunde }}"
      zielnote: "{{ inputs.zielnote }}"

  # 2. Je Satz ein kleiner Aufruf: nur dieser Satz, seine Note, die Zielnote
  - id: neu
    type: loop
    over: "{{ steps.liste }}"
    item_var: satz
    concurrency: 1
    on_error: collect
    steps:
      - id: umschreiben
        type: agent
        agent_id: zeugnis_schreiber
        task_id: zeugnis_satz_anpassen
        inputs:
          satz: "{{ satz.satz }}"
          bereich: "{{ satz.bereich }}"
          note: "{{ satz.note }}"
          zielnote: "{{ inputs.zielnote }}"
          aufgabe: "{{ satz.aufgabe }}"
          hinweise: "{{ inputs.hinweise or '' }}"

  # 3. Alter Satz → neuer Satz, ein Tool baut sie wörtlich ein
  - id: aenderungen
    type: script
    script: aenderungen
    execution_mode: python
    inputs:
      liste: "{{ steps.liste }}"
      antworten: "{{ steps.neu }}"
  - id: entwurf
    type: tool
    tool: apply_text_edits
    inputs:
      text: "{{ inputs.zeugnis }}"
      edits: "{{ steps.aenderungen.edits }}"
      insertions: "{{ steps.aenderungen.insertions }}"
---

# Arbeitszeugnis – anpassen

Bringt die Sätze eines geprüften Zeugnisses auf eine Zielnote, in beide
Richtungen (für Arbeitnehmer wie Arbeitgeber). Läuft als Teil von
*Arbeitszeugnis prüfen*, nach dessen Durchsicht.

| Schritt | Was passiert |
|---|---|
| `saetze`, `liste` | `split_text` zerlegt den Text in Sätze; Python sucht zu jedem bewerteten Zitat, dessen Note nicht die Zielnote ist, den ganzen Satz und legt fest: anheben oder absenken; fehlt die Schlussformel: ergänzen |
| `neu` | Je Satz `zeugnis_satz_anpassen` mit dem Agenten `zeugnis_schreiber` (eigenes Modell möglich) und dem Skill `zeugnis_schreiben`: nur dieser Satz, seine Note und die Zielnote |
| `aenderungen`, `entwurf` | Python setzt alter Satz → neuer Satz zusammen, `apply_text_edits` baut sie wörtlich ein; der übrige Text bleibt, wie er war |

Das Ergebnis: der Entwurf (`text`), die Änderungen (`edits`, `insertions`)
und die Sätze, für die das Modell keine Antwort gab (`offen`).

```python
def zu_aendern(saetze, befunde, zielnote):
    ziel, liste = float(zielnote), []
    # Der Ausscheidensgrund hat keine Notenstufen: er bleibt, wie er ist
    bewertet = [(x.get("bereich"), x) for x in befunde.get("saetze") or [] if x.get("bereich") != "Ausscheiden"]
    for bereich, x in bewertet:
        zitat = " ".join(str(x.get("zitat") or "").split())
        if not zitat or x.get("note") is None or abs(float(x["note"]) - ziel) <= 0.25:
            continue
        satz = next((s["text"] for s in saetze if zitat in " ".join(s["text"].split())), zitat)
        if all(s["satz"] != satz for s in liste):
            liste.append({"bereich": bereich, "satz": satz, "note": x["note"],
                          "aufgabe": "absenken" if float(x["note"]) < ziel else "anheben"})
    if not any(x.get("bereich") == "Schlussformel" for x in befunde.get("saetze") or []):
        liste.append({"bereich": "Schlussformel", "satz": "", "note": None, "aufgabe": "ergänzen"})
    return liste
```

```python
def aenderungen(liste, antworten):
    edits, insertions, offen = [], [], []
    for s, a in zip(liste, antworten or []):
        neu = a.get("neu") if isinstance(a, dict) else None
        if not neu:
            offen.append(s)
        elif s["satz"]:
            edits.append({"old": s["satz"], "new": neu, "reason": a.get("grund", "")})
        else:
            insertions.append({"after": "", "text": neu, "reason": a.get("grund", "")})
    return {"edits": edits, "insertions": insertions, "offen": offen}
```
