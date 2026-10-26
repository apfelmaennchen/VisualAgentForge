---
name: Arbeitszeugnis – prüfen (Sätze)
description: Bewertet ein Arbeitszeugnis Satz für Satz (der Agent je Satz eine ganze Note, die Gesamtformel per Code), sucht Warnsignale und Formmängel und rechnet die Gesamtnote; auf Wunsch markiert das Decision-Modell Sätze, bei denen es deutlich anders urteilt.
session_history: false
inputs:
  - name: zeugnis
    type: textarea
    label: Zeugnistext
  - name: zweitmeinung
    type: bool
    label: Zweitmeinung (Decision-Modell)
    default: false
    description: Jeden Satz zusätzlich mit dem Decision-Modell bewerten; liegt es zwei Noten neben dem Agenten oder ist es unsicher, steht der Satz unter "prüfen". Braucht Ollama 0.35+ und nimble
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
  #    Treffer, 98 % höchstens eine Note daneben), auf Wunsch dazu das
  #    Decision-Modell (65 % / 94 %)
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
      # Ohne erkannte Formel ("ordnungsgemäß" fehlt, keine Zufriedenheit) bewertet der Agent
      - id: modell
        type: condition
        condition: "not steps.formel"
        then:
          - id: agent
            type: agent
            agent_id: zeugnis_pruefer
            task_id: zeugnis_satz_bewerten
            inputs:
              satz: "{{ satz.satz }}"
              bereich: "{{ satz.bereich }}"
      - id: zweit
        type: condition
        condition: "inputs.zweitmeinung and satz.bereich not in ['Gesamtformel', 'Ausscheiden', 'Schlussformel']"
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
      - id: ergebnis
        type: script
        script: satz_ergebnis
        execution_mode: python
        inputs:
          satz: "{{ satz }}"
          code: "{{ steps.formel }}"
          agent: "{{ steps.modell }}"
          decision: "{{ steps.zweit }}"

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
Decision-Modell 65 % und 94 %, die Regel für die Gesamtformel 100 %.

| Schritt | Was passiert |
|---|---|
| `saetze`, `zuordnung`, `bewertbar` | `split_text` zerlegt den Text in Sätze; das Modell ordnet jeden einem Bereich zu (Task `zeugnis_saetze_zuordnen`, ohne Skill, ohne Noten); Python behält die bewertbaren |
| `noten` | Je Satz: die Gesamtformel nach Regel (`scripts/zeugnis_gesamtformel.py`), sonst der Agent (`zeugnis_satz_bewerten`, eine ganze Note mit dem Skill `zeugnis_leistung` oder `zeugnis_verhalten`); mit *Zweitmeinung* dazu das Decision-Modell für Leistung und Verhalten |
| `warnsignale`, `form` | Zwei Durchläufe über den ganzen Text: versteckte Kritik, Zeugnisart und Formmängel |
| `bewertung` | Python: Gesamtnote und Spanne (Gesamtformel und Verhalten doppelt gewichtet, Schlussformel und Ausscheiden nicht), fehlende Bereiche, Verhalten ohne Vorgesetzte, Kollegen oder Kunden, Schlussformel ohne Bedauern, Dank oder Wünsche, Teilnoten zwei Noten neben der Gesamtformel; mit Zweitmeinung die Sätze zum Prüfen |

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
    zeile = {"bereich": satz["bereich"], "zitat": satz["satz"]}
    if isinstance(code, dict):
        zeile.update(note=code["note"], grund=f"Formel '{code['formel']}' (Regel)")
    elif isinstance(agent, dict) and agent.get("note") is not None:
        zeile.update(note=int(round(float(agent["note"]))), grund=agent.get("grund", ""))
    else:
        zeile.update(note=None, grund="keine Note")
    antwort = (decision or {}).get("note") if isinstance(decision, dict) else None
    if isinstance(antwort, dict) and antwort.get("score") is not None:
        # Stufe 0 ist Note 6, Stufe 5 Note 1
        zeile["decision"] = round(6 - float(antwort["score"]), 1)
        zeile["konfidenz"] = antwort.get("confidence")
    return zeile
```

```python
def bewertung(zeugnis, saetze, warnsignale, form):
    saetze = [s for s in saetze or [] if isinstance(s, dict)]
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
    pruefen = [s for s in saetze if s.get("decision") is not None and s.get("note") is not None
               and (abs(s["decision"] - s["note"]) >= 2 or (s.get("konfidenz") or 1) < 0.5)]
    if any("decision" in s for s in saetze):
        ergebnis["pruefen"] = [{"bereich": s["bereich"], "agent": s["note"], "decision": s["decision"],
                                "konfidenz": s.get("konfidenz"), "zitat": s["zitat"]} for s in pruefen]
    # Die bewerteten Stellen: eine Redaktion danach darf sie nicht umformulieren
    ergebnis["zitate"] = [" ".join(s["zitat"].split()) for s in benotet]
    return {**ergebnis, "saetze": saetze, "warnsignale": (warnsignale or {}).get("befunde"), "form": form}
```
