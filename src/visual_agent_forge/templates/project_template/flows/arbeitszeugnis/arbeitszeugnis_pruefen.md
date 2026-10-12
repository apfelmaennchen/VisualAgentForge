---
name: Arbeitszeugnis prüfen
description: Prüft ein deutsches Arbeitszeugnis in vier kleinen Durchläufen (Leistung, Verhalten und Schluss, Warnsignale, Form), fasst sie zu einem Bericht mit Gesamtnote zusammen und formuliert auf Wunsch die schwachen Sätze um.
session_history: false
inputs:
  - name: zeugnis
    type: textarea
    label: Zeugnistext
    required: false
    description: Den Text hier einfügen, oder unten eine PDF-Datei angeben
  - name: datei
    type: text
    label: oder PDF-Datei
    required: false
    description: Eine PDF im Arbeitsordner der Session oder in knowledge/, z. B. 'zeugnisse/anna.pdf'
  - name: zweitmeinung
    type: bool
    label: Zweitmeinung (Decision-Modell)
    default: false
    description: Gesamtformel, Verhalten und Schluss zusätzlich mit Wahrscheinlichkeiten bewerten; braucht Ollama 0.35+ und nimble (vaf setup --with-decisions)
steps:
  # 1. Den Text besorgen: eine PDF liest ein Tool-Schritt (kein Modell)
  - id: pdf
    type: condition
    condition: "inputs.datei"
    then:
      - id: lesen
        type: tool
        tool: analyze_pdf_file
        inputs:
          file_path: "{{ inputs.datei }}"
          pages: "1-5"
  - id: text
    type: script
    script: zeugnis_text
    execution_mode: python
    inputs:
      eingabe: "{{ inputs.zeugnis }}"
      pdf: "{{ steps.pdf }}"

  # 2. Vier Durchläufe, jeder mit einem kleinen Skill und dem Zeugnistext:
  #    so bleibt jeder Aufruf klein genug für ein lokales Modell
  - id: leistung
    type: agent
    agent_id: zeugnis_pruefer
    task_id: zeugnis_leistung_pruefen
    inputs:
      zeugnis: "{{ steps.text }}"
  - id: verhalten
    type: agent
    agent_id: zeugnis_pruefer
    task_id: zeugnis_verhalten_pruefen
    inputs:
      zeugnis: "{{ steps.text }}"
  - id: warnsignale
    type: agent
    agent_id: zeugnis_pruefer
    task_id: zeugnis_warnsignale_pruefen
    inputs:
      zeugnis: "{{ steps.text }}"
  - id: form
    type: agent
    agent_id: zeugnis_pruefer
    task_id: zeugnis_form_pruefen
    inputs:
      zeugnis: "{{ steps.text }}"

  # 3. Auf Wunsch eine zweite, andere Methode für die wichtigsten Sätze:
  #    ein Decision-Schritt schreibt keinen Text, er gibt je Frage die
  #    Wahrscheinlichkeiten der Noten (Stufen von Note 6 bis Note 1)
  - id: zweit
    type: condition
    condition: "inputs.zweitmeinung"
    then:
      - id: noten
        type: decision
        state: "{{ steps.text }}"
        questions:
          leistung:
            type: score
            instructions: Welche Note gibt die zusammenfassende Leistungsbeurteilung (Zufriedenheitsformel) dieses Arbeitszeugnisses?
            criteria:
              - "Note 6: hat sich bemüht, die Aufgaben zu erledigen"
              - "Note 5: im Großen und Ganzen zu unserer Zufriedenheit"
              - "Note 4: zu unserer Zufriedenheit"
              - "Note 3: zu unserer vollen Zufriedenheit, stets zu unserer Zufriedenheit"
              - "Note 2: stets zu unserer vollen Zufriedenheit, zu unserer vollsten Zufriedenheit"
              - "Note 1: stets zu unserer vollsten Zufriedenheit"
          verhalten:
            type: score
            instructions: Welche Note gibt der Satz zum Verhalten gegenüber Vorgesetzten, Kollegen und Kunden?
            criteria:
              - "Note 6: bemühte sich um ein gutes Verhältnis, oder Verhalten fehlt"
              - "Note 5: insgesamt angemessen, im Wesentlichen einwandfrei"
              - "Note 4: gab zu keinen Beanstandungen Anlass, höflich und korrekt"
              - "Note 3: einwandfrei"
              - "Note 2: stets einwandfrei, stets vorbildlich"
              - "Note 1: stets sehr vorbildlich, stets und in jeder Hinsicht vorbildlich"
          schluss:
            type: score
            instructions: Wie gut ist die Schlussformel (Bedauern, Dank, Wünsche)?
            criteria:
              - "Note 6: keine Schlussformel"
              - "Note 5: viel Glück, Erfolg bei der Suche"
              - "Note 4: nur Wünsche, kein Dank"
              - "Note 3: Dank und Wünsche"
              - "Note 2: Bedauern, Dank für gute Zusammenarbeit, Wünsche"
              - "Note 1: großes Bedauern, Dank für ausgezeichnete Zusammenarbeit, beste Wünsche"

  # 4. Code fasst zusammen, rechnet die Gesamtnote und vergleicht mit der
  #    Zweitmeinung (kein Modell)
  - id: bericht
    type: script
    script: bericht
    execution_mode: python
    inputs:
      leistung: "{{ steps.leistung }}"
      verhalten: "{{ steps.verhalten }}"
      warnsignale: "{{ steps.warnsignale }}"
      form: "{{ steps.form }}"
      zweitmeinung: "{{ steps.zweit }}"

  # 5. Du liest den Bericht und entscheidest, ob umformuliert wird
  - id: durchsicht
    type: hitl
    message: "Der Bericht zum Arbeitszeugnis ist fertig. Sollen die schwachen Sätze umformuliert werden?"
    show: "{{ steps.bericht }}"
    form:
      - name: weiter
        type: choice
        label: Weiter
        options: [fertig, verbessern]
        default: fertig
      - name: zielnote
        type: choice
        label: Zielnote
        options: ["1", "2", "3"]
        default: "2"

  - id: umformulieren
    type: condition
    condition: "steps.durchsicht.weiter == 'verbessern'"
    then:
      - id: verbessert
        type: agent
        agent_id: zeugnis_pruefer
        task_id: zeugnis_verbessern
        inputs:
          zeugnis: "{{ steps.text }}"
          befunde: "{{ steps.bericht }}"
          zielnote: "{{ steps.durchsicht.zielnote }}"
---

# Arbeitszeugnis prüfen

Ein lokales Modell prüft ein Zeugnis besser in mehreren kleinen Schritten
als in einem großen: jeder Durchlauf lädt nur den Skill, den er braucht
(etwa 1.500 Tokens), und gibt seine Befunde als Daten zurück.

| Schritt | Was passiert |
|---|---|
| `pdf`, `text` | Eine PDF liest `analyze_pdf_file` (Seiten 1-5), sonst gilt der eingefügte Text |
| `leistung` | Skill `zeugnis_leistung`: jeder Leistungssatz mit Zitat und Note |
| `verhalten` | Skill `zeugnis_verhalten`: Verhalten, Ausscheidensgrund, Schlussformel |
| `warnsignale` | Skill `zeugnis_warnsignale`: versteckte Kritik mit Sicherheit |
| `form` | Skill `zeugnis_form`: Zeugnisart, Mängel, unzulässige Inhalte |
| `zweit` | Nur mit *Zweitmeinung*: ein Decision-Schritt (nimble) bewertet Gesamtformel, Verhalten und Schluss mit Wahrscheinlichkeiten, eine zweite Methode neben dem Agenten |
| `bericht` | Python: Tabellen und Gesamtnote (Gesamtformel und Verhalten doppelt gewichtet); mit Zweitmeinung der Vergleich: weichen beide um eine Note oder mehr ab, oder ist das Decision-Modell unsicher, steht das als **unsicher** im Bericht |
| `durchsicht` | Du liest den Bericht; *verbessern* mit Zielnote formuliert um |
| `verbessert` | Skill `zeugnis_schreiben`: alter → neuer Wortlaut |

Hilfe, keine Rechtsberatung. Die Notentabellen sind Erfahrungswerte.

```python
def zeugnis_text(eingabe, pdf):
    text = pdf if isinstance(pdf, str) and pdf.strip() else (eingabe or "")
    if not text.strip():
        raise ValueError("Kein Zeugnis: bitte den Text einfügen oder eine PDF-Datei angeben.")
    return text.strip()
```

```python
def _note(wert):
    try:
        return float(wert)
    except (TypeError, ValueError):
        return None


def _zeile(*zellen):
    return "| " + " | ".join(str(z).replace("|", "/").replace("\n", " ") for z in zellen) + " |"


def _zweit_note(antwort):
    """Die Note einer score-Antwort: Stufe 0 ist Note 6, Stufe 5 Note 1."""
    if not isinstance(antwort, dict) or _note(antwort.get("score")) is None:
        return None, None
    return round(6 - float(antwort["score"]), 1), _note(antwort.get("confidence"))


def vergleich(agent_note, antwort, name):
    """Eine Zeile Agent gegen Decision-Modell; unsicher bei einer Note
    Abstand oder niedriger Konfidenz."""
    note, konfidenz = _zweit_note(antwort)
    if note is None:
        return None
    text = f"Decision {note:g}" + (f" (Konfidenz {konfidenz:.2f})" if konfidenz is not None else "")
    agent = _note(agent_note)
    if agent is not None:
        text = f"Agent {agent:g}, " + text
    unsicher = (agent is not None and abs(agent - note) >= 1) or (konfidenz is not None and konfidenz < 0.5)
    return _zeile(name, text, "**unsicher**" if unsicher else "stimmt überein")


def bericht(leistung, verhalten, warnsignale, form, zweitmeinung=None):
    leistung = leistung if isinstance(leistung, dict) else {}
    verhalten = verhalten if isinstance(verhalten, dict) else {}
    warnsignale = warnsignale if isinstance(warnsignale, dict) else {}
    form = form if isinstance(form, dict) else {}

    zeilen = ["## Bewertung je Abschnitt", "", _zeile("Abschnitt", "Zitat", "Note", "Grund"),
              _zeile("---", "---", "---", "---")]
    gewichtet = []  # (Note, Gewicht)
    for satz in leistung.get("saetze") or []:
        note = _note(satz.get("note"))
        zeilen.append(_zeile(satz.get("bereich", ""), satz.get("zitat", ""), satz.get("note", ""), satz.get("grund", "")))
        if note:
            gewichtet.append((note, 2 if satz.get("bereich") == "Gesamtformel" else 1))
    v = verhalten.get("verhalten") or {}
    if v:
        zeilen.append(_zeile("Verhalten", v.get("zitat", ""), v.get("note", ""), v.get("grund", "")))
        if _note(v.get("note")):
            gewichtet.append((_note(v.get("note")), 2))
    s = verhalten.get("schluss") or {}
    if s:
        # Die Schlussformel ist ein Signal, geht aber nicht in die Note ein
        zeilen.append(_zeile("Schlussformel (Signal)", s.get("zitat", "") or "fehlt", s.get("note", ""), s.get("grund", "")))
    a = verhalten.get("ausscheiden") or {}
    if a.get("zitat"):
        zeilen.append(_zeile("Ausscheiden", a.get("zitat", ""), "", a.get("lesart", "")))

    kopf = ["# Bericht zum Arbeitszeugnis", ""]
    if form.get("zeugnisart"):
        kopf.append(f"**Zeugnisart:** {form['zeugnisart']}")
    if gewichtet:
        mittel = sum(n * g for n, g in gewichtet) / sum(g for _, g in gewichtet)
        noten = [n for n, _ in gewichtet]
        kopf.append(f"**Gesamtnote:** etwa {mittel:.1f} (Spanne {min(noten):g} bis {max(noten):g}; "
                    "Gesamtformel und Verhalten doppelt gewichtet)")
    kopf.append("")

    hinweise = []
    for titel, eintraege in (("Fehlende Leistungsbereiche", leistung.get("fehlend")),
                             ("Widersprüche", leistung.get("widersprueche")),
                             ("Fehlende Gruppen beim Verhalten", v.get("fehlende_gruppen")),
                             ("Fehlt in der Schlussformel", s.get("fehlt")),
                             ("Unzulässige Inhalte", form.get("unzulaessig")),
                             ("Am Original prüfen", form.get("am_original_pruefen"))):
        if eintraege:
            hinweise.append(f"- **{titel}:** " + "; ".join(str(e) for e in eintraege))
    for mangel in form.get("maengel") or []:
        hinweise.append(f"- **Form, {mangel.get('punkt', '')}:** {mangel.get('befund', '')}")

    zweit = []
    if isinstance(zweitmeinung, dict):
        formel = next((x for x in leistung.get("saetze") or [] if x.get("bereich") == "Gesamtformel"), {})
        zeilen_zweit = [vergleich(formel.get("note"), zweitmeinung.get("leistung"), "Gesamtformel"),
                        vergleich(v.get("note"), zweitmeinung.get("verhalten"), "Verhalten"),
                        vergleich(s.get("note"), zweitmeinung.get("schluss"), "Schlussformel")]
        zeilen_zweit = [z for z in zeilen_zweit if z]
        if zeilen_zweit:
            zweit = ["## Zweitmeinung (Decision-Modell)", "", _zeile("Abschnitt", "Noten", "Ergebnis"),
                     _zeile("---", "---", "---")] + zeilen_zweit + [""]

    signale = ["## Warnsignale", ""]
    befunde = warnsignale.get("befunde") or []
    if befunde:
        signale += [_zeile("Technik", "Zitat", "Deutung", "Sicherheit"), _zeile("---", "---", "---", "---")]
        signale += [_zeile(b.get("technik", ""), b.get("zitat", ""), b.get("deutung", ""), b.get("sicherheit", ""))
                    for b in befunde]
    else:
        signale.append("Keine gefunden.")

    teile = kopf + zeilen + [""] + zweit
    if hinweise:
        teile += ["## Hinweise", ""] + hinweise + [""]
    teile += signale + ["", "*Hilfe, keine Rechtsberatung; die Notentabellen sind Erfahrungswerte.*"]
    return "\n".join(teile)
```
