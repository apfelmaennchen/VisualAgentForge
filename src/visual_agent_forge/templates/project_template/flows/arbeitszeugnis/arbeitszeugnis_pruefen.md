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

  # 4. Code rechnet, was ein Modell nicht zuverlässig kann: die Gesamtnote
  #    und den Vergleich mit der Zweitmeinung; die Befunde reicht er durch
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

  # 5. Du liest die Bewertung (die Durchsicht zeigt die Daten als Tabellen)
  #    und entscheidest, ob umformuliert wird
  - id: durchsicht
    type: hitl
    message: "Gesamtnote etwa **{{ steps.bewertung.get('gesamtnote', '–') }}** (Spanne {{ steps.bewertung.get('spanne', '–') }}). Sollen Sätze auf eine Zielnote gebracht werden (angehoben oder abgesenkt)?"
    show: "{{ steps.bewertung }}"
    form:
      - name: weiter
        type: choice
        label: Weiter
        options: [fertig, anpassen]
        default: fertig
      - name: zielnote
        type: choice
        label: Zielnote
        options: ["1", "2", "3", "4", "5"]
        default: "2"
      - name: hinweise
        type: textarea
        label: Hinweise (frei)
        required: false
        description: "Was beim Anpassen zu beachten ist, z. B. 'Führung eines Teams von 8 ergänzen' oder 'Schlussformel ohne Bedauern'"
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
      - name: straffen
        type: bool
        label: Unternehmensdarstellung straffen
        default: false
      - name: korrektur
        type: bool
        label: Rechtschreibung und Form korrigieren
        default: false
      - name: max_woerter
        type: number
        label: Höchstens so viele Wörter
        required: false
        description: Zwei Seiten sind etwa 800 bis 900 Wörter

  - id: umformulieren
    type: condition
    condition: "steps.durchsicht.weiter == 'anpassen'"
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

      # 6. Auf Wunsch: Code baut die Änderungen wörtlich in den Text ein
      #    (kein Modell, das dabei andere Sätze verändern könnte); du
      #    bearbeitest den Entwurf und übernimmst ihn
      - id: mit_entwurf
        type: condition
        condition: "steps.durchsicht.entwurf"
        then:
          - id: entwurf
            type: script
            script: entwurf
            execution_mode: python
            inputs:
              zeugnis: "{{ steps.text }}"
              anpassung: "{{ steps.angepasst }}"
              bewertung: "{{ steps.bewertung }}"

          # 7. Auf Wunsch: ein Agent überarbeitet den ganzen Entwurf nach den
          #    angehakten Aufträgen (die Bewertung bleibt), Code prüft das
          #    Ergebnis: geänderte Sätze, Länge, Bewertung noch wörtlich da?
          - id: redigieren
            type: condition
            condition: "steps.durchsicht.endzeugnis or steps.durchsicht.straffen or steps.durchsicht.korrektur or steps.durchsicht.max_woerter"
            then:
              - id: redigiert
                type: agent
                agent_id: zeugnis_pruefer
                task_id: zeugnis_redigieren
                inputs:
                  zeugnis: "{{ steps.entwurf.text }}"
                  geschuetzt: "{{ steps.entwurf.geschuetzt }}"
                  endzeugnis: "{{ steps.durchsicht.endzeugnis }}"
                  austritt: "{{ steps.durchsicht.austritt or '' }}"
                  straffen: "{{ steps.durchsicht.straffen }}"
                  korrektur: "{{ steps.durchsicht.korrektur }}"
                  max_woerter: "{{ steps.durchsicht.max_woerter or '' }}"
                  hinweise: "{{ steps.durchsicht.hinweise or '' }}"
              - id: pruefung
                type: script
                script: pruefung
                execution_mode: python
                inputs:
                  vorher: "{{ steps.entwurf.text }}"
                  nachher: "{{ steps.redigiert }}"
                  geschuetzt: "{{ steps.entwurf.geschuetzt }}"
                  max_woerter: "{{ steps.durchsicht.max_woerter }}"
                  nicht_gefunden: "{{ steps.entwurf.nicht_gefunden }}"

          - id: endfassung
            type: hitl
            message: "{{ steps.entwurf.eingebaut }} Änderung(en) eingebaut.{% if steps.entwurf.nicht_gefunden %} **Nicht im Text gefunden, bitte von Hand einbauen:** {{ steps.entwurf.nicht_gefunden | length }}.{% endif %}{% if steps.redigieren %} Redigiert ({{ steps.redigieren.woerter }} Wörter).{% for w in steps.redigieren.warnungen %} **{{ w }}**{% endfor %}{% endif %} Bearbeite den Entwurf und übernimm ihn."
            show: "{{ steps.redigieren or steps.entwurf.nicht_gefunden or steps.angepasst }}"
            form:
              - name: zeugnis
                type: textarea
                label: Zeugnisentwurf
                default: "{{ steps.redigieren.text if steps.redigieren else steps.entwurf.text }}"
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
| `bewertung` | Python, nur das Rechnen: Gesamtnote und Spanne (Gesamtformel und Verhalten doppelt gewichtet, die Schlussformel nicht), mit Zweitmeinung der Vergleich: eine Note oder mehr Abstand, oder Konfidenz unter 0,5, ist **unsicher**. Die Befunde reicht der Schritt unverändert durch |
| `durchsicht` | Du liest die Bewertung, als Tabellen dargestellt; *anpassen* mit Zielnote (1-5) und freien Hinweisen |
| `angepasst` | Skill `zeugnis_schreiben`: Änderungen alter → neuer Wortlaut und Ergänzungen, in beide Richtungen. Ob ein Satz angehoben, abgesenkt oder belassen wird, legt die Task-Vorlage aus seiner Note fest, nicht das Modell |
| `entwurf` | Nur mit *Vollständigen Entwurf erstellen*: Python ersetzt jeden alten Wortlaut im Text (Zeilenumbrüche aus der PDF zählen nicht) und fügt Ergänzungen nach ihrem Satz ein; was es nicht findet, listet es auf |
| `redigiert` | Nur wenn in der Durchsicht etwas angehakt ist (Endzeugnis, straffen, Rechtschreibung und Form, Wortzahl): Skill `zeugnis_redaktion` überarbeitet den ganzen Entwurf; die bewertenden Formulierungen bekommt er als geschützt mit |
| `pruefung` | Python: welche Sätze sich geändert haben (vorher/nachher), Wortzahl, und ob jede geschützte Formulierung noch wörtlich im Text steht; sonst eine Warnung |
| `endfassung` | Der Entwurf (redigiert, wenn gewählt) in einem Textfeld zum Bearbeiten, darüber die Prüfung; dein Text ist das Ergebnis des Laufs |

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


def bewertung(leistung, verhalten, warnsignale, form, zweitmeinung=None):
    saetze = leistung.get("saetze") or []
    v, s = verhalten.get("verhalten") or {}, verhalten.get("schluss") or {}
    formel = next((x for x in saetze if x.get("bereich") == "Gesamtformel"), {})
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
    return {**ergebnis, "leistung": saetze, "verhalten": v, "schlussformel": s,
            "ausscheiden": verhalten.get("ausscheiden"), "fehlende_bereiche": leistung.get("fehlend"),
            "widersprueche": leistung.get("widersprueche"), "warnsignale": warnsignale.get("befunde"),
            "form": form}
```

```python
import difflib
import re


def _muster(satz):
    """Der Satz als Suchmuster: Leerraum und Zeilenumbrüche (aus der PDF)
    zählen nicht, typografische und gerade Anführungszeichen gelten gleich."""
    worte = [re.escape(w) for w in (satz or "").split()]
    muster = r"\s+".join(worte)
    muster = re.sub('[„“”"]', '[„“”"]', muster)  # one pass: the class is not scanned again
    return re.compile(muster) if worte else None


def entwurf(zeugnis, anpassung, bewertung=None):
    text, eingebaut, nicht_gefunden, geschuetzt = zeugnis, 0, [], []
    for aenderung in (anpassung or {}).get("aenderungen") or []:
        muster = _muster(aenderung.get("alt"))
        treffer = muster.search(text) if muster else None
        if treffer:
            text = text[:treffer.start()] + aenderung.get("neu", "") + text[treffer.end():]
            eingebaut += 1
            geschuetzt.append(aenderung.get("neu", ""))
        else:
            nicht_gefunden.append({"art": "Änderung", "alt": aenderung.get("alt"), "neu": aenderung.get("neu")})
    for ergaenzung in (anpassung or {}).get("ergaenzungen") or []:
        muster = _muster(ergaenzung.get("nach"))
        treffer = muster.search(text) if muster else None
        if treffer:
            text = text[:treffer.end()] + " " + ergaenzung.get("text", "") + text[treffer.end():]
            eingebaut += 1
            geschuetzt.append(ergaenzung.get("text", ""))
        else:
            nicht_gefunden.append({"art": "Ergänzung", "alt": ergaenzung.get("nach") or "(Ende)",
                                   "neu": ergaenzung.get("text")})
    # Die bewertenden Stellen, die unverändert blieben, gehören auch dazu:
    # eine Redaktion danach darf sie nicht umformulieren
    bewertung = bewertung or {}
    zitate = [x.get("zitat") for x in bewertung.get("leistung") or []]
    zitate += [(bewertung.get(k) or {}).get("zitat") for k in ("verhalten", "schlussformel")]
    geschuetzt += [z for z in zitate if z and _muster(z) and _muster(z).search(text)]
    return {"text": text, "eingebaut": eingebaut, "nicht_gefunden": nicht_gefunden,
            "geschuetzt": [g for g in geschuetzt if g]}


def _ohne_vorspann(text):
    """Das Zeugnis ohne Code-Block und ohne Einleitungszeile eines Modells
    ('Hier ist das überarbeitete Zeugnis:')."""
    zeilen = (text or "").strip().strip("`").splitlines()
    if zeilen and zeilen[0].rstrip().endswith(":") and len(zeilen[0]) < 120:
        zeilen = zeilen[1:]
    return "\n".join(zeilen).strip()


def _saetze(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n\s*\n", text or "") if s.strip()]


def pruefung(vorher, nachher, geschuetzt, max_woerter=None, nicht_gefunden=None):
    nachher = _ohne_vorspann(nachher)
    alt, neu = _saetze(vorher), _saetze(nachher)
    geaendert = [{"vorher": " ".join(alt[a1:a2]) or "–", "nachher": " ".join(neu[b1:b2]) or "–"}
                 for op, a1, a2, b1, b2 in difflib.SequenceMatcher(a=alt, b=neu, autojunk=False).get_opcodes()
                 if op != "equal"]
    fehlt = [g for g in geschuetzt or [] if _muster(g) and not _muster(g).search(nachher)]
    woerter, warnungen = len(nachher.split()), []
    if fehlt:
        warnungen.append(f"Bewertung verändert? {len(fehlt)} geschützte Formulierung(en) nicht mehr wörtlich "
                         "im Text (beim Endzeugnis kann es die Zeitform sein).")
    if max_woerter and woerter > int(max_woerter):
        warnungen.append(f"{woerter} Wörter, mehr als {int(max_woerter)}.")
    return {"text": nachher, "woerter": f"{len((vorher or '').split())} → {woerter}", "warnungen": warnungen,
            "bewertung_nicht_woertlich": fehlt, "geaenderte_saetze": geaendert,
            "nicht_gefunden": nicht_gefunden or []}
```
