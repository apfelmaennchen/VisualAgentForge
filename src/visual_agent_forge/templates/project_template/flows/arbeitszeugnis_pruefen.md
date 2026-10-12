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

  # 3. Code fasst zusammen und rechnet die Gesamtnote (kein Modell)
  - id: bericht
    type: script
    script: bericht
    execution_mode: python
    inputs:
      leistung: "{{ steps.leistung }}"
      verhalten: "{{ steps.verhalten }}"
      warnsignale: "{{ steps.warnsignale }}"
      form: "{{ steps.form }}"

  # 4. Du liest den Bericht und entscheidest, ob umformuliert wird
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
| `bericht` | Python: Tabellen und Gesamtnote (Gesamtformel und Verhalten doppelt gewichtet) |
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


def bericht(leistung, verhalten, warnsignale, form):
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

    signale = ["## Warnsignale", ""]
    befunde = warnsignale.get("befunde") or []
    if befunde:
        signale += [_zeile("Technik", "Zitat", "Deutung", "Sicherheit"), _zeile("---", "---", "---", "---")]
        signale += [_zeile(b.get("technik", ""), b.get("zitat", ""), b.get("deutung", ""), b.get("sicherheit", ""))
                    for b in befunde]
    else:
        signale.append("Keine gefunden.")

    teile = kopf + zeilen + [""]
    if hinweise:
        teile += ["## Hinweise", ""] + hinweise + [""]
    teile += signale + ["", "*Hilfe, keine Rechtsberatung; die Notentabellen sind Erfahrungswerte.*"]
    return "\n".join(teile)
```
