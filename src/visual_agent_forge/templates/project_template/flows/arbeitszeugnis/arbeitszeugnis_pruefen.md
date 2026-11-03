---
name: Arbeitszeugnis prüfen
description: Prüft ein deutsches Arbeitszeugnis Satz für Satz (eine ganze Note je Satz, die Gesamtformel per Code), dazu Warnsignale und Form, rechnet die Gesamtnote, zeigt dir alle Befunde zur Durchsicht und formuliert auf Wunsch die schwachen Sätze um.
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
  - name: methode
    type: choice
    label: Bewertung der Sätze
    options: [Agent je Satz, Decision vorsortieren]
    default: Agent je Satz
    description: "Vorsortieren: das Decision-Modell bewertet jeden Leistungs- und Verhaltenssatz, der Agent nur die, bei denen es unter der Schwelle sicher ist; im Testsatz gleich genau, etwa halb so viele Agent-Aufrufe. Braucht Ollama 0.35+ und nimble (vaf setup --with-decisions)"
  - name: schwelle
    type: number
    label: Schwelle für die Decision (Vorsortieren)
    default: 0.8
    description: Ab dieser Konfidenz gilt die Note des Decision-Modells, darunter bewertet der Agent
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

  # 2. Die Prüfung, als eigener Flow: Satz für Satz eine ganze Note (die
  #    Gesamtformel per Code), Warnsignale und Form über den ganzen Text,
  #    Code rechnet die Gesamtnote
  - id: bewertung
    type: flow
    flow_ref: zeugnis_pruefen
    inputs:
      zeugnis: "{{ steps.text }}"
      methode: "{{ inputs.methode }}"
      schwelle: "{{ inputs.schwelle }}"

  # 3. Du liest die Bewertung (die Durchsicht zeigt die Daten als Tabellen)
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
      # Redaktion des Entwurfs, nur was angehakt ist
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
      # 4. Satz für Satz auf die Zielnote, als eigener Flow: Code findet die
      #    Sätze, das Modell schreibt je Satz den neuen, ein Tool baut ein
      - id: angepasst
        type: flow
        flow_ref: zeugnis_anpassen
        inputs:
          zeugnis: "{{ steps.text }}"
          befunde: "{{ steps.bewertung }}"
          zielnote: "{{ steps.durchsicht.zielnote }}"
          hinweise: "{{ steps.durchsicht.hinweise }}"

      # 5. Auf Wunsch: Abschnitt für Abschnitt redigieren, als eigener Flow;
      #    die bewertenden Formulierungen sind geschützt
      - id: redigieren
        type: condition
        condition: "steps.durchsicht.endzeugnis or steps.durchsicht.korrektur or steps.durchsicht.max_woerter or steps.durchsicht.hinweise"
        then:
          - id: redigiert
            type: flow
            flow_ref: zeugnis_redigieren
            inputs:
              zeugnis: "{{ steps.angepasst.text }}"
              geschuetzt: "{{ steps.angepasst.edits | map(attribute='new') | list + steps.angepasst.insertions | map(attribute='text') | list + steps.bewertung.zitate }}"
              endzeugnis: "{{ steps.durchsicht.endzeugnis }}"
              zielnote: "{{ steps.durchsicht.zielnote }}"
              austritt: "{{ steps.durchsicht.austritt }}"
              korrektur: "{{ steps.durchsicht.korrektur }}"
              max_woerter: "{{ steps.durchsicht.max_woerter }}"
              hinweise: "{{ steps.durchsicht.hinweise }}"

      - id: endfassung
        type: hitl
        message: "{{ steps.angepasst.applied }} Satz/Sätze auf Note {{ steps.durchsicht.zielnote }} gebracht.{% if steps.angepasst.offen %} **Ohne Vorschlag, bitte von Hand anpassen:** {% for s in steps.angepasst.offen %}„{{ s.satz or s.bereich }}“{{ '; ' if not loop.last else '.' }}{% endfor %}{% endif %}{% if steps.angepasst.not_found %} **Nicht im Text gefunden: {{ steps.angepasst.not_found | length }}.**{% endif %}{% if steps.redigieren %} Redigiert: {{ steps.redigieren.words_before }} → {{ steps.redigieren.words_after }} Wörter{% if steps.redigieren.over_limit %}, **mehr als {{ steps.durchsicht.max_woerter }}**{% endif %}.{% if steps.redigieren.missing_details | rejectattr('only_endings') | list %} **Bewertung verändert? {{ steps.redigieren.missing_details | rejectattr('only_endings') | list | length }} geschützte Formulierung(en) deutlich anders (unten: passage → closest).**{% endif %}{% if steps.redigieren.missing_details | selectattr('only_endings') | list %} {{ steps.redigieren.missing_details | selectattr('only_endings') | list | length }} nur in den Wortendungen geändert (Zeitform).{% endif %}{% endif %} Bearbeite den Entwurf und übernimm ihn."
        show: "{{ steps.redigieren or steps.angepasst.edits + steps.angepasst.insertions }}"
        form:
          - name: zeugnis
            type: textarea
            label: Zeugnisentwurf
            default: "{{ steps.redigieren.text if steps.redigieren else steps.angepasst.text }}"
          - name: weiter
            type: buttons
            options: [Entwurf übernehmen]
---

# Arbeitszeugnis prüfen

Ein lokales Modell prüft ein Zeugnis besser in vielen kleinen Schritten als
in einem großen: es bewertet Satz für Satz, jeder Aufruf lädt nur den
kleinen Skill seines Bereichs, und Code rechnet.

| Schritt | Was passiert |
|---|---|
| `pdf`, `text` | Eine PDF liest `analyze_pdf_file` (Seiten 1-5), sonst gilt der eingefügte Text |
| `bewertung` | Der Flow **Arbeitszeugnis – prüfen (Sätze)**: das Modell ordnet jeden Satz einem Bereich zu, bewertet jeden bewertbaren Satz einzeln mit einer ganzen Note (die Gesamtformel nach Regel), sucht Warnsignale und Formmängel; Python rechnet Gesamtnote und Spanne (Gesamtformel und Verhalten doppelt gewichtet) und nennt, was fehlt oder nicht zusammenpasst. Mit *Decision vorsortieren* bewertet das Decision-Modell zuerst; der Agent nur die Sätze, bei denen es unter der *Schwelle* sicher ist |
| `durchsicht` | Du liest die Bewertung, als Tabellen dargestellt; Knopf *Zeugnis anpassen* mit Zielnote (1-5) und freien Hinweisen, oder *Fertig* |
| `angepasst` | Der Flow **Arbeitszeugnis – anpassen**: Code sucht zu jedem bewerteten Satz, dessen Note nicht die Zielnote ist, den ganzen Satz; das Modell schreibt je Satz den neuen (Skill `zeugnis_schreiben`, anheben oder absenken); `apply_text_edits` baut sie wörtlich ein. Fehlt die Schlussformel, schlägt es eine vor |
| `redigiert` | Nur wenn in der Durchsicht etwas angehakt ist (Endzeugnis, Rechtschreibung und Form, Wortzahl) oder Hinweise stehen: der Flow **Arbeitszeugnis – redigieren** überarbeitet den Entwurf Abschnitt für Abschnitt (die bewertenden Formulierungen geschützt) und zeigt mit `compare_texts`, was sich geändert hat; eine Warnung nur, wenn sich mehr als Wortendungen (Zeitform) geändert hat |
| `endfassung` | Der Entwurf (redigiert, wenn gewählt) in einem Textfeld zum Bearbeiten, darüber die Prüfung; *Entwurf übernehmen*: dein Text ist das Ergebnis des Laufs |

Hilfe, keine Rechtsberatung. Die Notentabellen sind Erfahrungswerte.

```python
def zeugnis_text(eingabe, pdf):
    text = pdf if isinstance(pdf, str) and pdf.strip() else (eingabe or "")
    if not text.strip():
        raise ValueError("Kein Zeugnis: bitte den Text einfügen oder eine PDF-Datei angeben.")
    return text.strip()
```
