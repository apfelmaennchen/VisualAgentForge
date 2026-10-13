---
name: Zeugnis – auf Zielnote anpassen
description: Bringt die Sätze eines Arbeitszeugnisses auf eine Zielnote, in beide Richtungen (anheben oder wahrheitsgemäß absenken), als Änderungen alter → neuer Wortlaut und Ergänzungen, die ein Flow-Schritt einbauen kann.
input_variables:
  - zeugnis
  - befunde
  - zielnote
  - hinweise
output_format: json
output_schema:
  type: object
  properties:
    edits:
      type: array
      description: Je geänderter Satz eine Änderung
      items:
        type: object
        properties:
          old:
            type: string
            description: "Der alte Wortlaut, wörtlich und vollständig aus dem Zeugnis kopiert"
          new:
            type: string
            description: Der neue Wortlaut in der Zielnote
          reason:
            type: string
            description: Ein Halbsatz, warum
        required: [old, new, reason]
    insertions:
      type: array
      description: Sätze, die es noch nicht gibt (z. B. eine fehlende Schlussformel)
      items:
        type: object
        properties:
          after:
            type: string
            description: "Der Satz des Zeugnisses, nach dem der neue Satz steht, wörtlich; leer: ans Ende"
          text:
            type: string
          reason:
            type: string
        required: [after, text, reason]
  required: [edits, insertions]
---
Lade den Skill `zeugnis_schreiben` und bringe die Sätze dieses
Arbeitszeugnisses auf die **Zielnote {{ zielnote }}**. Das gilt in beide
Richtungen: ein Satz mit schlechterer Note wird angehoben, ein Satz mit
besserer Note wird sachlich und wahrheitsgemäß abgesenkt. Was die Liste
unten bei jedem Satz sagt, gilt; Sätze mit "unverändert" bleiben, wie sie
sind. Die Formulierungen je Note stehen in `zeugnis_schreiben`; lade keinen
weiteren Skill.

Je geänderter Satz eine Änderung (`edits`): der alte Wortlaut **wörtlich
aus dem Zeugnis kopiert** (`old`; ein Programm sucht ihn im Text und
ersetzt ihn), der neue Wortlaut (`new`) und ein Halbsatz, warum (`reason`).
Fehlt etwas ganz (z. B. die Schlussformel), eine Ergänzung (`insertions`):
der neue Satz in der Zielnote (`text`) und der Satz, nach dem er stehen
soll (`after`, wörtlich wie im Zeugnis unten, nicht in deiner neuen
Fassung). Erfinde keine Tatsachen: wo eine bessere Note
konkrete Leistungen braucht, markiere `[…]`. Jeder Satz mit "anheben"
oder "absenken" in der Liste unten braucht eine Änderung; geh die Liste
am Ende noch einmal durch.
{%- if hinweise %}

Hinweise der Person, die das Zeugnis bearbeitet (sie gehen vor, solange sie
den Grenzen des Skills nicht widersprechen):
{{ hinweise }}
{%- endif %}
{% set ziel = zielnote | float %}
{%- macro aufgabe(note) -%}
{%- if note is none or note == "" -%}prüfen
{%- elif note | float > ziel + 0.25 -%}anheben auf Note {{ zielnote }}
{%- elif note | float < ziel - 0.25 -%}absenken auf Note {{ zielnote }}
{%- else -%}unverändert
{%- endif -%}
{%- endmacro %}

Die Sätze mit ihrer Note aus der Prüfung (1 = sehr gut) und was zu tun ist:
{% for satz in befunde.leistung %}
- {{ satz.bereich }}: „{{ satz.zitat }}“ – Note {{ satz.note }} → {{ aufgabe(satz.note) }}
{%- endfor %}
- Verhalten: „{{ befunde.verhalten.zitat }}“ – Note {{ befunde.verhalten.note }} → {{ aufgabe(befunde.verhalten.note) }}
{%- if befunde.schlussformel.zitat %}
- Schlussformel: „{{ befunde.schlussformel.zitat }}“ – Note {{ befunde.schlussformel.note }} → {{ aufgabe(befunde.schlussformel.note) }}
{%- else %}
- Schlussformel: fehlt → einen Satz in Note {{ zielnote }} vorschlagen
{%- endif %}
{%- if befunde.fehlende_bereiche %}
- Es fehlt: {{ befunde.fehlende_bereiche | join(', ') }} → nur als Lücke `[…]` vorschlagen, nicht ausformulieren
{%- endif %}
{%- for b in befunde.warnsignale or [] %}
- Warnsignal ({{ b.technik }}): „{{ b.zitat }}“ – {{ b.deutung }}
{%- endfor %}

<zeugnis>
{{ zeugnis }}
</zeugnis>
