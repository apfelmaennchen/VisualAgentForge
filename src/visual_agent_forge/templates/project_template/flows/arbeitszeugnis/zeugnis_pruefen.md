---
name: Arbeitszeugnis – prüfen (Sätze)
description: Bewertet ein Arbeitszeugnis Satz für Satz (je Satz eine ganze Note vom Agenten, oder das Decision-Modell sortiert vor und der Agent bewertet nur die unsicheren; die Gesamtformel per Code), sucht Warnsignale und Formmängel und rechnet die Gesamtnote.
session_history: false
inputs:
  - name: zeugnis
    type: textarea
    label: Zeugnistext
  - name: methode
    type: choice
    label: Bewertung der Sätze
    options: [Agent je Satz, Decision vorsortieren]
    default: Agent je Satz
    description: "Vorsortieren: das Decision-Modell bewertet jeden Leistungs- und Verhaltenssatz in Sekundenbruchteilen, der Agent nur die, bei denen es unter der Schwelle sicher ist; im Testsatz gleich genau, etwa halb so viele Agent-Aufrufe. Braucht Ollama 0.35+ und nimble (vaf setup --with-decisions)"
  - name: schwelle
    type: number
    label: Schwelle für die Decision (Vorsortieren)
    default: 0.8
    description: "Ab dieser Konfidenz gilt die Note des Decision-Modells, darunter bewertet der Agent; der Flow Testsatz messen zeigt, welche Schwelle für deine Modelle passt"
output: bewertung
steps:
  # 1. Code zerlegt den Text in Sätze, das Modell ordnet nur zu: kein
  #    Abschreiben, jedes Zitat ist der Satz, wie er im Text steht
  - id: saetze
    type: tool
    tool: split_text
    inputs:
      text: "{{ inputs.zeugnis }}"
      by: sentence
  - id: zuordnung
    type: agent
    agent_id: zeugnis_pruefer
    task_id: zeugnis_saetze_zuordnen
    inputs:
      teile: "{{ steps.saetze.parts }}"
  - id: bewertbar
    type: script
    script: bewertbar
    execution_mode: python
    inputs:
      teile: "{{ steps.saetze.parts }}"
      zuordnung: "{{ steps.zuordnung }}"

  # 2. Je Satz eine Note: die Gesamtformel nach Regel (im Testsatz 100 %),
  #    die übrigen der Agent mit dem kleinen Skill seines Bereichs (81 %
  #    Treffer, 98 % höchstens eine Note daneben). Beim Vorsortieren zuerst
  #    das Decision-Modell: ab Konfidenz 0,9 traf es 86 % (der Agent bei
  #    denselben Sätzen 87 %), unter 0,7 nur gut 40 %
  - id: noten
    type: loop
    over: "{{ steps.bewertbar }}"
    item_var: satz
    concurrency: 1
    on_error: collect
    steps:
      - id: formel
        type: condition
        condition: "satz.bereich == 'Gesamtformel'"
        then:
          - id: code
            type: script
            script: zeugnis_gesamtformel
            execution_mode: python
            inputs:
              satz: "{{ satz.satz }}"
      # Für Ausscheiden und Schlussformel hat die Decision keine Stufen
      - id: vor
        type: condition
        condition: "inputs.methode == 'Decision vorsortieren' and not steps.formel and satz.bereich not in ['Ausscheiden', 'Schlussformel']"
        then:
          - id: decision
            type: decision
            state: "{{ satz.satz }}"
            questions:
              note:
                type: score
                instructions: "Welche Note gibt dieser Satz aus einem deutschen Arbeitszeugnis (Bereich: {{ satz.bereich }})?"
                criteria:
                  - "Note 6: bemühte sich, hatte Gelegenheit, zeigte Verständnis"
                  - "Note 5: im Großen und Ganzen, im Wesentlichen, meist, durchaus, nicht zu beanstanden"
                  - "Note 4: ohne Lob und ohne Steigerung: zufriedenstellend, korrekt, erforderlich, ausreichend"
                  - "Note 3: Lob ohne stets/jederzeit: gut, einwandfrei, solide, zu unserer vollen Zufriedenheit"
                  - "Note 2: stets/jederzeit mit Lob, eine Steigerung weniger als sehr gut: stets gut, stets einwandfrei, stets volle Zufriedenheit"
                  - "Note 1: stets/jederzeit und eine Steigerung: stets sehr gut, vollste Zufriedenheit, äußerst, weit überdurchschnittlich, stets sehr vorbildlich"
      # Der Agent: ohne erkannte Formel und ohne sichere Decision
      - id: modell
        type: condition
        condition: "not steps.formel and not (steps.vor and (steps.vor.note.confidence or 0) >= (inputs.schwelle or 0.8) | float)"
        then:
          - id: agent
            type: agent
            agent_id: zeugnis_pruefer
            task_id: zeugnis_satz_bewerten
            inputs:
              satz: "{{ satz.satz }}"
              bereich: "{{ satz.bereich }}"
      - id: ergebnis
        type: script
        script: satz_ergebnis
        execution_mode: python
        inputs:
          satz: "{{ satz }}"
          code: "{{ steps.formel }}"
          agent: "{{ steps.modell }}"
          decision: "{{ steps.vor }}"

  # 3. Was nur der ganze Text zeigt, in zwei kleinen Durchläufen
  - id: warnsignale
    type: agent
    agent_id: zeugnis_pruefer
    task_id: zeugnis_warnsignale_pruefen
    inputs:
      zeugnis: "{{ inputs.zeugnis }}"
  - id: form
    type: agent
    agent_id: zeugnis_pruefer
    task_id: zeugnis_form_pruefen
    inputs:
      zeugnis: "{{ inputs.zeugnis }}"

  # 4. Code rechnet: Gesamtnote, was fehlt, was nicht zusammenpasst
  - id: bewertung
    type: script
    script: bewertung
    execution_mode: python
    inputs:
      zeugnis: "{{ inputs.zeugnis }}"
      saetze: "{{ steps.noten }}"
      warnsignale: "{{ steps.warnsignale }}"
      form: "{{ steps.form }}"
---

# Arbeitszeugnis – prüfen (Sätze)

Die Prüfung von **Arbeitszeugnis prüfen**, als eigener Flow: ein lokales
Modell bewertet einen Satz zuverlässiger als ein ganzes Zeugnis. Im
Testsatz (172 Sätze mit bekannter Note, gemma4:26b) traf der Agent Satz
für Satz 81 % genau und lag bei 98 % höchstens eine Note daneben; das
Decision-Modell 65 % und 94 %, die Regel für die Gesamtformel 100 %. Das
Decision-Modell ist aber nur dort unsicher, wo es sich irrt: mit Schwelle
0,8 (Decision ab dieser Konfidenz, sonst der Agent) kamen 79 % / 97 %
heraus, so viel wie nur mit dem Agenten, bei halb so vielen Agent-Aufrufen.

| Schritt | Was passiert |
|---|---|
| `saetze`, `zuordnung`, `bewertbar` | `split_text` zerlegt den Text in Sätze; das Modell ordnet jeden einem Bereich zu (Task `zeugnis_saetze_zuordnen`, ohne Skill, ohne Noten); Python behält die bewertbaren |
| `noten` | Je Satz: die Gesamtformel nach Regel (`scripts/zeugnis_gesamtformel.py`), sonst der Agent (`zeugnis_satz_bewerten`, eine ganze Note mit dem Skill `zeugnis_leistung` oder `zeugnis_verhalten`). Mit *Decision vorsortieren* bewertet zuerst das Decision-Modell jeden Leistungs- und Verhaltenssatz; ab der *Schwelle* (Konfidenz, Standard 0,8) gilt seine Note, darunter bewertet der Agent. Die Spalte `von` sagt, wer die Note gab |
| `warnsignale`, `form` | Zwei Durchläufe über den ganzen Text: versteckte Kritik, Zeugnisart und Formmängel |
| `bewertung` | Python: Gesamtnote und Spanne (Gesamtformel und Verhalten doppelt gewichtet, Schlussformel und Ausscheiden nicht), fehlende Bereiche, Verhalten ohne Vorgesetzte, Kollegen oder Kunden, Schlussformel ohne Bedauern, Dank oder Wünsche, Teilnoten zwei Noten neben der Gesamtformel, und wie viele Noten von Regel, Agent und Decision kamen |

Das Ergebnis (`bewertung`) nimmt **Arbeitszeugnis – anpassen** als
Befunde: jeder Satz mit Bereich, Zitat und Note.

```python
def bewertbar(teile, zuordnung):
    bereiche = {z.get("nr"): z.get("bereich") for z in (zuordnung or {}).get("saetze") or []}
    return [{"nr": t["nr"], "bereich": bereiche[t["nr"]], "satz": t["text"]} for t in teile
            if bereiche.get(t["nr"]) not in (None, "ohne Bewertung")]
```

```python
def satz_ergebnis(satz, code=None, agent=None, decision=None):
    zeile = {"bereich": satz["bereich"], "zitat": satz["satz"], "note": None, "grund": "keine Note", "von": None}
    antwort = decision.get("note") if isinstance(decision, dict) else None
    if isinstance(antwort, dict) and antwort.get("score") is not None:
        # Stufe 0 ist Note 6, Stufe 5 Note 1 (wie im Testsatz)
        konfidenz = antwort.get("confidence") or 0
        zeile.update(note=6 - round(float(antwort["score"])), von="Decision",
                     grund=f"Konfidenz {konfidenz:.2f}", konfidenz=konfidenz)
    if isinstance(code, dict):
        zeile.update(note=code["note"], grund=f"Formel '{code['formel']}'", von="Regel")
    elif isinstance(agent, dict) and agent.get("note") is not None:
        # Der Agent bewertet nur, wo die Decision zu unsicher war: seine Note gilt
        zeile.update(note=int(round(float(agent["note"]))), grund=agent.get("grund", ""), von="Agent")
    return zeile
```

```python
def bewertung(zeugnis, saetze, warnsignale, form):
    # Ein Satz, dessen Bewertung fehlschlug (on_error: collect), steht als {error, item} da
    fehler = [s for s in saetze or [] if isinstance(s, dict) and "error" in s]
    saetze = [s for s in saetze or [] if isinstance(s, dict) and "bereich" in s]
    benotet = [s for s in saetze if s.get("note") is not None]
    formel = next((s for s in benotet if s["bereich"] == "Gesamtformel"), None)
    leistung = [s for s in benotet if s["bereich"] not in ("Verhalten", "Ausscheiden", "Schlussformel")]
    verhalten = [s for s in benotet if s["bereich"] == "Verhalten"]
    # Gesamtformel und Verhalten (zusammen) zählen doppelt, Schluss und Ausscheiden nicht
    noten = [(s["note"], 2 if s is formel else 1) for s in leistung]
    if verhalten:
        noten.append((sum(s["note"] for s in verhalten) / len(verhalten), 2))
    ergebnis = {}
    if noten:
        ergebnis["gesamtnote"] = round(sum(n * g for n, g in noten) / sum(g for _, g in noten), 1)
        ergebnis["spanne"] = f"{min(n for n, _ in noten):g} bis {max(n for n, _ in noten):g}"
    hinweise = []
    if fehler:
        hinweise.append(f"Nicht bewertet: {len(fehler)} Satz/Sätze ({fehler[0]['error']}), z. B. "
                        f"„{(fehler[0].get('item') or {}).get('satz', '')}“")
    gefunden = {s["bereich"] for s in saetze}
    fehlend = [b for b in ("Gesamtformel", "Engagement", "Fachwissen", "Arbeitsweise", "Arbeitserfolg",
                           "Verhalten", "Schlussformel") if b not in gefunden]
    if fehlend:
        hinweise.append("Kein Satz zu: " + ", ".join(fehlend))
    text_verhalten = " ".join(s["zitat"] for s in saetze if s["bereich"] == "Verhalten").lower()
    gruppen = [g for g, wort in (("Vorgesetzte", "vorgesetzt"), ("Kollegen", "kolleg"), ("Kunden", "kunde"))
               if text_verhalten and wort not in text_verhalten]
    if gruppen:
        hinweise.append("Verhalten ohne: " + ", ".join(gruppen) + " (Kunden nur, wenn die Stelle Kundenkontakt hat)")
    schluss = " ".join(s["zitat"] for s in saetze if s["bereich"] == "Schlussformel").lower()
    teile = [t for t, wort in (("Bedauern", "bedauer"), ("Dank", "dank"), ("Wünsche", "wünsch"))
             if schluss and wort not in schluss and not (t == "Bedauern" and "zwischenzeugnis" in zeugnis.lower())]
    if teile:
        hinweise.append("Schlussformel ohne: " + ", ".join(teile))
    if formel:
        for s in leistung:
            if s is not formel and abs(s["note"] - formel["note"]) >= 2:
                hinweise.append(f"{s['bereich']} (Note {s['note']}) passt nicht zur Gesamtformel (Note {formel['note']})")
    ergebnis["hinweise"] = hinweise
    von = [s["von"] for s in benotet]
    ergebnis["noten_von"] = ", ".join(f"{name} {von.count(name)}" for name in ("Regel", "Agent", "Decision")
                                      if name in von)
    # Die bewerteten Stellen: eine Redaktion danach darf sie nicht umformulieren
    ergebnis["zitate"] = [" ".join(s["zitat"].split()) for s in benotet]
    return {**ergebnis, "saetze": saetze, "warnsignale": (warnsignale or {}).get("befunde"), "form": form}
```
