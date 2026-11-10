---
name: Arbeitszeugnis – Testsatz messen
description: Bewertet Zeugnissätze mit bekannter Note, mit dem Decision-Modell, die Gesamtformel auch mit Code und auf Wunsch mit dem Agenten, und zeigt, wie oft jede Methode die Note trifft.
session_history: false
inputs:
  - name: datei
    type: file
    label: Testsatz (CSV)
    default: examples/zeugnis_testsatz.csv
    description: "Eine CSV (hochladen oder aus der Workbench wählen) mit den Spalten bereich;note;satz (weitere Spalten zählen nicht), höchstens 300 Zeilen"
  - name: agent
    type: bool
    label: Auch den Agenten bewerten lassen
    default: false
    description: Langsam (etwa 15 s je Satz mit gemma4:26b); das Decision-Modell braucht Sekundenbruchteile. Erst mit dem Agenten zeigt die Auswertung, welche Schwelle sich zum Vorsortieren eignet
  - name: anzahl
    type: number
    label: Höchstens so viele Sätze
    default: 300
  - name: bereiche
    type: list
    label: Nur diese Bereiche
    required: false
    description: "Leer: alle; z. B. Gesamtformel und Verhalten, eine Zeile je Bereich"
output: auswertung
steps:
  # 1. Die Sätze: das Tool liefert höchstens 100 Zeilen je Aufruf
  - id: teil1
    type: tool
    tool: analyze_tabular_file
    inputs: {file_path: "{{ inputs.datei }}", rows: "0-99"}
  - id: teil2
    type: tool
    tool: analyze_tabular_file
    inputs: {file_path: "{{ inputs.datei }}", rows: "100-199"}
  - id: teil3
    type: tool
    tool: analyze_tabular_file
    inputs: {file_path: "{{ inputs.datei }}", rows: "200-299"}

  - id: zeilen
    type: script
    script: auswahl
    execution_mode: python
    inputs:
      zeilen: "{{ steps.teil1.rows + steps.teil2.rows + steps.teil3.rows }}"
      bereiche: "{{ inputs.bereiche }}"
      anzahl: "{{ inputs.anzahl }}"

  # 2. Je Satz eine Note vom Decision-Modell, die Gesamtformel auch von
  #    Code, auf Wunsch vom Agenten
  - id: saetze
    type: loop
    over: "{{ steps.zeilen }}"
    item_var: zeile
    concurrency: 1
    on_error: collect
    steps:
      - id: decision
        type: decision
        state: "{{ zeile.satz }}"
        questions:
          note:
            type: score
            instructions: "Welche Note gibt dieser Satz aus einem deutschen Arbeitszeugnis (Bereich: {{ zeile.bereich }})?"
            criteria:
              - "Note 6: bemühte sich, hatte Gelegenheit, zeigte Verständnis"
              - "Note 5: im Großen und Ganzen, im Wesentlichen, meist, durchaus, nicht zu beanstanden"
              - "Note 4: ohne Lob und ohne Steigerung: zufriedenstellend, korrekt, erforderlich, ausreichend"
              - "Note 3: Lob ohne stets/jederzeit: gut, einwandfrei, solide, zu unserer vollen Zufriedenheit"
              - "Note 2: stets/jederzeit mit Lob, eine Steigerung weniger als sehr gut: stets gut, stets einwandfrei, stets volle Zufriedenheit"
              - "Note 1: stets/jederzeit und eine Steigerung: stets sehr gut, vollste Zufriedenheit, äußerst, weit überdurchschnittlich, stets sehr vorbildlich"
      - id: formel
        type: condition
        condition: "zeile.bereich == 'Gesamtformel'"
        then:
          - id: code
            type: script
            script: zeugnis_gesamtformel
            execution_mode: python
            inputs:
              satz: "{{ zeile.satz }}"
      - id: modell
        type: condition
        condition: "inputs.agent"
        then:
          - id: agent
            type: agent
            agent_id: zeugnis_pruefer
            task_id: zeugnis_satz_bewerten
            inputs:
              satz: "{{ zeile.satz }}"
              bereich: "{{ zeile.bereich }}"
      - id: paar
        type: script
        script: paar
        execution_mode: python
        inputs:
          decision: "{{ steps.decision.note }}"
          code: "{{ steps.formel }}"
          agent: "{{ steps.modell }}"

  # 3. Code zählt die Treffer
  - id: auswertung
    type: script
    script: auswertung
    execution_mode: python
    inputs:
      zeilen: "{{ steps.zeilen }}"
      ergebnisse: "{{ steps.saetze }}"
---

# Arbeitszeugnis – Testsatz messen

Wie gut treffen die Methoden des Flows *Arbeitszeugnis prüfen* die Note
eines Satzes? Der Testsatz ist eine Liste von Sätzen, deren Note eine
Quelle festgelegt hat (Ratgeber, Personalberatung); der Flow lässt jeden
Satz bewerten und zählt.

| Schritt | Was passiert |
|---|---|
| `teil1`-`teil3` | `analyze_tabular_file` liest die CSV (je Aufruf höchstens 100 Zeilen) |
| `zeilen` | Python: nur die gewählten Bereiche, höchstens *anzahl* Sätze |
| `decision` | Das Decision-Modell gibt je Satz die Wahrscheinlichkeiten der Noten 6 bis 1, ohne Text |
| `code` | Nur für die Gesamtformel: `scripts/zeugnis_gesamtformel.py` liest die Formel nach Regeln ("stets", "vollste", Einschränkungen), wie der Prüf-Flow |
| `agent` | Nur mit *Auch den Agenten bewerten lassen*: `zeugnis_pruefer` bewertet den Satz mit `zeugnis_leistung` oder `zeugnis_verhalten`, wie im Prüf-Flow |
| `auswertung` | Python: Treffer, eine Note daneben, zu gut oder zu streng, je Methode und je Bereich; je Konfidenzband, wie oft das Decision-Modell trifft (und der Agent bei denselben Sätzen); mit Agent je Schwelle, was Vorsortieren ergäbe (Decision ab der Schwelle, sonst der Agent) und wie viele Sätze an den Agenten gingen; die Sätze mit Abweichung |

Die Beispieldatei `examples/zeugnis_testsatz.csv` in der Workbench hat 16
Sätze aus den Tabellen der Skills; eine eigene Liste mit denselben Spalten
lädst du unter *Testsatz* hoch oder wählst sie aus der Workbench (als
Vorgabe: *Edit › Flow inputs › Default*, damit sie bleibt). Ratgeber widersprechen sich in Einzelfällen um
eine Note: "eine daneben" ist deshalb so wichtig wie der Treffer.

```python
def auswahl(zeilen, bereiche=None, anzahl=300):
    gewaehlt = [z for z in zeilen if not bereiche or z.get("bereich") in bereiche]
    return gewaehlt[:int(anzahl or 300)]
```

```python
def paar(decision, code=None, agent=None):
    # Note 6 - Stufe: die Stufen laufen von Note 6 (0) bis Note 1 (5)
    note = 6 - round(decision["score"]) if decision else None
    return {"decision": note, "konfidenz": decision.get("confidence") if decision else None,
            "code": code.get("note") if isinstance(code, dict) else None,
            "agent": agent.get("note") if isinstance(agent, dict) else None}
```

```python
def auswertung(zeilen, ergebnisse):
    paare = [(z, e or {}) for z, e in zip(zeilen, ergebnisse or [])]
    methoden, bereiche, abweichungen = [], {}, []
    # Only the methods that graded something: no empty agent column
    namen = [n for n in ("decision", "code", "agent") if any(e.get(n) is not None for _, e in paare)]
    for name in namen:
        diffs = [float(e[name]) - float(z["note"]) for z, e in paare if e.get(name) is not None]
        if diffs:
            methoden.append({"methode": name, "saetze": len(diffs),
                             "treffer": f"{sum(abs(d) < 0.5 for d in diffs) / len(diffs):.0%}",
                             "hoechstens_eine_daneben": f"{sum(abs(d) <= 1 for d in diffs) / len(diffs):.0%}",
                             "zu_gut": sum(d <= -0.5 for d in diffs), "zu_streng": sum(d >= 0.5 for d in diffs)})
    for z, e in paare:
        b = bereiche.setdefault(z["bereich"], {"bereich": z["bereich"], "saetze": 0, **{n: 0 for n in namen}})
        b["saetze"] += 1
        for name in namen:
            if e.get(name) is not None and abs(float(e[name]) - float(z["note"])) < 0.5:
                b[name] += 1
        if any(e.get(n) is not None and abs(float(e[n]) - float(z["note"])) >= 0.5 for n in namen):
            abweichungen.append({"bereich": z["bereich"], "soll": int(float(z["note"])),
                                 **{n: e.get(n) for n in namen}, "satz": z["satz"]})
    ergebnis = {"methoden": methoden, "je_bereich": list(bereiche.values())}
    # Taugt die Konfidenz zum Vorsortieren? Je Band: wie oft die Decision
    # trifft, und der Agent bei denselben Sätzen; je Schwelle: Decision ab
    # der Schwelle, darunter der Agent. Ohne Gesamtformel (die hat der Code)
    rows = [(z, e) for z, e in paare if e.get("decision") is not None and e.get("konfidenz") is not None
            and z["bereich"] != "Gesamtformel"]

    def anteil(werte):
        return f"{sum(werte) / len(werte):.0%}" if werte else "–"

    def trifft(note, soll):
        return note is not None and abs(float(note) - float(soll)) < 0.5

    def daneben(note, soll):
        return note is not None and abs(float(note) - float(soll)) <= 1

    if rows:
        ergebnis["je_konfidenz"] = []
        for lo, hi in ((0, 0.5), (0.5, 0.7), (0.7, 0.9), (0.9, 1.01)):
            band = [(z, e) for z, e in rows if lo <= e["konfidenz"] < hi]
            if band:
                ergebnis["je_konfidenz"].append({
                    "konfidenz": f"{lo:.1f}–{min(hi, 1):.1f}", "saetze": len(band),
                    "decision": anteil([trifft(e["decision"], z["note"]) for z, e in band]),
                    "decision_eine_daneben": anteil([daneben(e["decision"], z["note"]) for z, e in band]),
                    "agent": anteil([trifft(e["agent"], z["note"]) for z, e in band if e.get("agent") is not None])})
    if rows and all(e.get("agent") is not None for _, e in rows):
        ergebnis["schwellen"] = []
        for schwelle in (0.0, 0.5, 0.6, 0.7, 0.8, 0.9, 1.01):
            noten = [(e["decision"] if e["konfidenz"] >= schwelle else e["agent"], z["note"]) for z, e in rows]
            ergebnis["schwellen"].append({
                "schwelle": "nur Agent" if schwelle > 1 else ("nur Decision" if schwelle == 0 else f"{schwelle:.1f}"),
                "an_agent": anteil([e["konfidenz"] < schwelle for _, e in rows]),
                "treffer": anteil([trifft(n, soll) for n, soll in noten]),
                "hoechstens_eine_daneben": anteil([daneben(n, soll) for n, soll in noten])})
    ergebnis["abweichungen"] = abweichungen
    return ergebnis
```
