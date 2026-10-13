---
name: Arbeitszeugnis prüfen
description: Prüft ein deutsches Arbeitszeugnis in vier kleinen Durchläufen (Leistung, Verhalten und Schluss, Warnsignale, Form), rechnet die Gesamtnote, zeigt dir alle Befunde zur Durchsicht und formuliert auf Wunsch die schwachen Sätze um.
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
              - "Note 2: stets einwandfrei, stets vorbildlich, stets gut"
              - "Note 1: stets sehr vorbildlich, stets und in jeder Hinsicht vorbildlich, stets/jederzeit sehr gut"
          schluss:
            type: score
            instructions: Wie gut ist die Schlussformel (Bedauern, Dank, Wünsche)? Ein Zwischenzeugnis hat kein Bedauern; dort zählen Dank und Freude auf die weitere Zusammenarbeit.
            criteria:
              - "Note 6: keine Schlussformel"
              - "Note 5: viel Glück, Erfolg bei der Suche"
              - "Note 4: nur Wünsche, kein Dank"
              - "Note 3: Dank und Wünsche ohne Bedauern; Zwischenzeugnis: Dank für die bisherige Arbeit"
              - "Note 2: Bedauern, Dank für gute Zusammenarbeit, Wünsche; Zwischenzeugnis: Dank für die bisherige gute Zusammenarbeit"
              - "Note 1: großes Bedauern, Dank für ausgezeichnete Zusammenarbeit, beste Wünsche; Zwischenzeugnis: Dank für die stets ausgezeichnete Arbeit, Freude auf die weitere Zusammenarbeit"

  # 4. Code rechnet, was ein Modell nicht zuverlässig kann: die Note der
  #    Gesamtformel (ein fester Satz, scripts/zeugnis_gesamtformel.py), die
  #    Gesamtnote und den Vergleich mit der Zweitmeinung
  - id: formel
    type: script
    script: zeugnis_gesamtformel
    execution_mode: python
    inputs:
      satz: "{{ ((steps.leistung.saetze | selectattr('bereich', 'equalto', 'Gesamtformel') | map(attribute='zitat') | list) + [''])[0] }}"
  - id: bewertung
    type: script
    script: bewertung
    execution_mode: python
    inputs:
      leistung: "{{ steps.leistung }}"
      verhalten: "{{ steps.verhalten }}"
      warnsignale: "{{ steps.warnsignale }}"
      form: "{{ steps.form }}"
      zweitmeinung: "{{ steps.zweit }}"
      formel_code: "{{ steps.formel }}"

  # 5. Du liest die Bewertung (die Durchsicht zeigt die Daten als Tabellen)
  #    und entscheidest, ob umformuliert wird
  - id: durchsicht
    type: hitl
    message: "Gesamtnote etwa **{{ steps.bewertung.get('gesamtnote', '–') }}** (Spanne {{ steps.bewertung.get('spanne', '–') }}). Zum Umformulieren (Sätze auf die Zielnote anheben oder absenken) die Felder ausfüllen und **Zeugnis anpassen** klicken; **Fertig** beendet den Lauf mit der Bewertung."
    show: "{{ steps.bewertung }}"
    form:
      - name: zielnote
        type: choice
        label: Zielnote
        options: ["1", "2", "3", "4", "5"]
        default: "2"
      - name: hinweise
        type: textarea
        label: Hinweise (frei)
        required: false
        description: "Was beim Anpassen und Überarbeiten zu beachten ist, z. B. 'Führung eines Teams von 8 ergänzen', 'Schlussformel ohne Bedauern' oder 'Unternehmensdarstellung auf zwei Sätze straffen'"
      - name: entwurf
        type: bool
        label: Vollständigen Entwurf erstellen
        default: true
        description: Die Änderungen in den Zeugnistext einbauen und als Entwurf zum Bearbeiten zeigen
      # Redaktion des ganzen Entwurfs, nur mit Entwurf und nur was angehakt ist
      - name: endzeugnis
        type: bool
        label: Auf Endzeugnis umstellen
        default: false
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
        description: Zwei Seiten sind etwa 800 bis 900 Wörter
      # Ein Knopf je Option: der Klick ist die Antwort und sendet ab
      - name: weiter
        type: buttons
        options: [Zeugnis anpassen, Fertig]

  - id: umformulieren
    type: condition
    condition: "steps.durchsicht.weiter == 'Zeugnis anpassen'"
    then:
      - id: angepasst
        type: agent
        agent_id: zeugnis_pruefer
        task_id: zeugnis_anpassen
        inputs:
          zeugnis: "{{ steps.text }}"
          befunde: "{{ steps.bewertung }}"
          zielnote: "{{ steps.durchsicht.zielnote }}"
          hinweise: "{{ steps.durchsicht.hinweise or '' }}"

      # 6. Auf Wunsch: ein Tool baut die Änderungen wörtlich in den Text ein
      #    (kein Modell, das dabei andere Sätze verändern könnte)
      - id: mit_entwurf
        type: condition
        condition: "steps.durchsicht.entwurf"
        then:
          - id: entwurf
            type: tool
            tool: apply_text_edits
            inputs:
              text: "{{ steps.text }}"
              edits: "{{ steps.angepasst.edits }}"
              insertions: "{{ steps.angepasst.insertions }}"

          # 7. Auf Wunsch: ein Agent überarbeitet den ganzen Entwurf nach den
          #    angehakten Aufträgen (die Bewertung ist geschützt); ein Tool
          #    zeigt, was er geändert hat
          - id: redigieren
            type: condition
            condition: "steps.durchsicht.endzeugnis or steps.durchsicht.korrektur or steps.durchsicht.max_woerter or steps.durchsicht.hinweise"
            then:
              - id: redigiert
                type: agent
                agent_id: zeugnis_pruefer
                task_id: zeugnis_redigieren
                inputs:
                  zeugnis: "{{ steps.entwurf.text }}"
                  geschuetzt: "{{ steps.angepasst.edits | map(attribute='new') | list + steps.angepasst.insertions | map(attribute='text') | list + steps.bewertung.zitate }}"
                  endzeugnis: "{{ steps.durchsicht.endzeugnis }}"
                  zielnote: "{{ steps.durchsicht.zielnote }}"
                  austritt: "{{ steps.durchsicht.austritt or '' }}"
                  korrektur: "{{ steps.durchsicht.korrektur }}"
                  max_woerter: "{{ steps.durchsicht.max_woerter or '' }}"
                  hinweise: "{{ steps.durchsicht.hinweise or '' }}"
              - id: pruefung
                type: tool
                tool: compare_texts
                inputs:
                  before: "{{ steps.entwurf.text }}"
                  after: "{{ steps.redigiert }}"
                  keep: "{{ steps.angepasst.edits | map(attribute='new') | list + steps.angepasst.insertions | map(attribute='text') | list + steps.bewertung.zitate }}"
                  max_words: "{{ steps.durchsicht.max_woerter }}"

          - id: endfassung
            type: hitl
            message: "{{ steps.entwurf.applied }} Änderung(en) eingebaut.{% if steps.entwurf.not_found %} **Nicht im Text gefunden, bitte von Hand einbauen: {{ steps.entwurf.not_found | length }}.**{% endif %}{% for s in steps.bewertung.leistung + [steps.bewertung.verhalten, steps.bewertung.schlussformel] if s.zitat and s.note and ((s.note | float) - (steps.durchsicht.zielnote | float)) | abs > 0.25 and (s.zitat.split() | join(' ')) in (steps.entwurf.text.split() | join(' ')) %}{% if loop.first %} **Noch nicht auf Note {{ steps.durchsicht.zielnote }} gebracht, bitte von Hand anpassen:**{% endif %} „{{ s.zitat }}“ (Note {{ s.note }}){{ ';' if not loop.last else '.' }}{% endfor %}{% if steps.redigieren %} Redigiert: {{ steps.redigieren.words_before }} → {{ steps.redigieren.words_after }} Wörter{% if steps.redigieren.over_limit %}, **mehr als {{ steps.durchsicht.max_woerter }}**{% endif %}.{% if steps.redigieren.missing_details | rejectattr('only_endings') | list %} **Bewertung verändert? {{ steps.redigieren.missing_details | rejectattr('only_endings') | list | length }} geschützte Formulierung(en) deutlich anders (unten: passage → closest).**{% endif %}{% if steps.redigieren.missing_details | selectattr('only_endings') | list %} {{ steps.redigieren.missing_details | selectattr('only_endings') | list | length }} nur in den Wortendungen geändert (Zeitform).{% endif %}{% endif %} Bearbeite den Entwurf und übernimm ihn."
            show: "{{ steps.redigieren or steps.entwurf.not_found or steps.angepasst }}"
            form:
              - name: zeugnis
                type: textarea
                label: Zeugnisentwurf
                default: "{{ steps.redigieren.text if steps.redigieren else steps.entwurf.text }}"
              - name: weiter
                type: buttons
                options: [Entwurf übernehmen]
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
| `formel` | Python (`scripts/zeugnis_gesamtformel.py`): die Note der Gesamtformel nach Regel ("stets", "vollste", Einschränkungen); weicht das Modell ab, gilt sie (im Testsatz 20 von 20, das Decision-Modell 9) |
| `bewertung` | Python, nur das Rechnen: Gesamtnote und Spanne (Gesamtformel und Verhalten doppelt gewichtet, die Schlussformel nicht), mit Zweitmeinung der Vergleich: eine Note oder mehr Abstand, oder Konfidenz unter 0,5, ist **unsicher**. Die Befunde reicht der Schritt unverändert durch |
| `durchsicht` | Du liest die Bewertung, als Tabellen dargestellt; Knopf *Zeugnis anpassen* mit Zielnote (1-5) und freien Hinweisen, oder *Fertig* |
| `angepasst` | Skill `zeugnis_schreiben`: Änderungen alter → neuer Wortlaut und Ergänzungen, in beide Richtungen. Ob ein Satz angehoben, abgesenkt oder belassen wird, legt die Task-Vorlage aus seiner Note fest, nicht das Modell |
| `entwurf` | Nur mit *Vollständigen Entwurf erstellen*: das Tool `apply_text_edits` ersetzt jeden alten Wortlaut im Text (Zeilenumbrüche aus der PDF zählen nicht) und fügt Ergänzungen nach ihrem Satz ein; was es nicht findet, listet es auf |
| `redigiert` | Nur wenn in der Durchsicht etwas angehakt ist (Endzeugnis, Rechtschreibung und Form, Wortzahl) oder Hinweise stehen (z. B. 'Unternehmensdarstellung straffen'): Skill `zeugnis_redaktion` überarbeitet den ganzen Entwurf; die bewertenden Formulierungen bekommt er als geschützt mit |
| `pruefung` | Das Tool `compare_texts`: welche Sätze sich geändert haben (vorher/nachher), Wortzahl, und welche geschützte Formulierung nicht mehr wörtlich im Text steht, mit der ähnlichsten Stelle; eine Warnung nur, wenn sich mehr als Wortendungen (Zeitform) geändert hat |
| `endfassung` | Der Entwurf (redigiert, wenn gewählt) in einem Textfeld zum Bearbeiten, darüber die Prüfung; *Entwurf übernehmen*: dein Text ist das Ergebnis des Laufs |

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


def _vergleich(abschnitt, agent, antwort):
    """Agent gegen Decision-Modell; dessen Stufe 0 ist Note 6, Stufe 5 Note 1."""
    if not isinstance(antwort, dict) or _note(antwort.get("score")) is None:
        return None
    decision, konfidenz, agent = round(6 - float(antwort["score"]), 1), _note(antwort.get("confidence")), _note(agent)
    unsicher = (agent is not None and abs(agent - decision) >= 1) or (konfidenz is not None and konfidenz < 0.5)
    return {"abschnitt": abschnitt, "agent": agent, "decision": decision, "konfidenz": konfidenz,
            "ergebnis": "unsicher" if unsicher else "stimmt überein"}


def bewertung(leistung, verhalten, warnsignale, form, zweitmeinung=None, formel_code=None):
    saetze = leistung.get("saetze") or []
    v, s = verhalten.get("verhalten") or {}, verhalten.get("schluss") or {}
    formel = next((x for x in saetze if x.get("bereich") == "Gesamtformel"), {})
    # Die Formel nach Regel; weicht das Modell ab, gilt der Code
    if formel and isinstance(formel_code, dict) and _note(formel.get("note")) != formel_code["note"]:
        formel["grund"] = f"Formel '{formel_code['formel']}' (Modell: Note {formel.get('note')})"
        formel["note"] = formel_code["note"]
    # Gesamtformel und Verhalten zählen doppelt, die Schlussformel nicht
    noten = [(_note(x.get("note")), 2 if x is formel else 1) for x in saetze] + [(_note(v.get("note")), 2)]
    noten = [(n, g) for n, g in noten if n is not None]
    ergebnis = {}
    if noten:
        ergebnis["gesamtnote"] = round(sum(n * g for n, g in noten) / sum(g for _, g in noten), 1)
        ergebnis["spanne"] = f"{min(n for n, _ in noten):g} bis {max(n for n, _ in noten):g}"
    if isinstance(zweitmeinung, dict):
        vergleiche = [_vergleich("Gesamtformel", formel.get("note"), zweitmeinung.get("leistung")),
                      _vergleich("Verhalten", v.get("note"), zweitmeinung.get("verhalten")),
                      _vergleich("Schlussformel", s.get("note"), zweitmeinung.get("schluss"))]
        ergebnis["zweitmeinung"] = [x for x in vergleiche if x]
    # Die Befunde unverändert, für die Durchsicht und das Umformulieren
    # Die bewerteten Stellen: eine Redaktion danach darf sie nicht umformulieren
    ergebnis["zitate"] = [x.get("zitat") for x in [*saetze, v, s] if x.get("zitat")]
    return {**ergebnis, "leistung": saetze, "verhalten": v, "schlussformel": s,
            "ausscheiden": verhalten.get("ausscheiden"), "fehlende_bereiche": leistung.get("fehlend"),
            "widersprueche": leistung.get("widersprueche"), "warnsignale": warnsignale.get("befunde"),
            "form": form}
```

